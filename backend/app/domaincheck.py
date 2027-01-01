"""Checks that emails from an address can be trusted by other mail servers.

A check email goes from the customer's account to Clivoy's own check inbox. The server of that inbox
writes its SPF, DKIM and DMARC results into the Authentication-Results header, and those are the
results we keep. DNS is read only to say what to add when a result is not a pass.
"""
import email
import imaplib
import logging
import re
import secrets
import smtplib
from datetime import timedelta
from email import policy
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from uuid import UUID

import dns.exception
import dns.resolver
from sqlalchemy import or_, select

from . import providers, sender
from .config import settings
from .db import system_session
from .errors import Problem
from .models import Business, Control, SmtpAccount
from .mime import MAIL
from .net import PinnedIMAP
from .services import live
from .timeutil import now

log = logging.getLogger(__name__)
CHECKS = ("spf", "dkim", "dmarc")
GIVE_UP = timedelta(minutes=30)
AGAIN_IF_FAILING, AGAIN_IF_PASSING = timedelta(days=1), timedelta(days=7)


# --- The header ---------------------------------------------------------------------------

def _parts(value: str) -> list[list[str]]:
    """Splits the header at ; and spaces. Comments are dropped, and quoted text is kept in one piece,
    so words that a sender put inside an address or a comment are never read as results."""
    parts, word, depth, quoted, i = [[]], "", 0, False, 0
    while i < len(value):
        c = value[i]
        if c == "\\" and (quoted or depth):
            i += 1
            word += value[i:i + 1] if quoted and not depth else ""
        elif quoted:
            quoted = c != '"'
            word += c if quoted else ""
        elif depth:
            depth += (c == "(") - (c == ")")
        elif c == '"':
            quoted = True
        elif c == "(":
            depth = 1
        elif c == ";" or c.isspace():
            if word:
                parts[-1].append(word)
                word = ""
            if c == ";":
                parts.append([])
        else:
            word += c
        i += 1
    if word:
        parts[-1].append(word)
    return parts


def _same_domain(value: str, domain: str) -> bool:
    """Equal, or one is a subdomain of the other, which is what DMARC accepts by default."""
    other = value.rsplit("@", 1)[-1].lower().rstrip(".")
    return "." in other and (other == domain or domain.endswith("." + other) or other.endswith("." + domain))


def read_results(raw: bytes, address: str, auth_server: str) -> dict | None:
    """{"spf": state, "dkim": state, "dmarc": state, "signed_by": domain}. A state of None means a temporary
    problem. Returns None if this is not a check of `address` by our own server.

    Only the topmost header counts: our server adds its own above everything the sender wrote."""
    message = email.message_from_bytes(raw, policy=policy.compat32)
    if parseaddr(str(message.get("From", "")))[1].lower() != address.lower():
        return None
    parts = _parts(str(message.get("Authentication-Results", "")))
    if not parts[0] or parts[0][0].lower() != auth_server.lower():
        return None
    domain = address.rsplit("@", 1)[1].lower()
    found = {c: [] for c in CHECKS}
    for words in parts[1:]:
        method, _, result = words[0].partition("=") if words else ("", "", "")
        method = method.split("/")[0].lower()
        if method in found:
            found[method].append((result.lower(), {k.lower(): v for k, _, v in (w.partition("=") for w in words[1:])}))

    signed_by = ""

    def state(check: str) -> str | None:
        nonlocal signed_by
        results = [r for r, _ in found[check]]
        for result, about in found[check]:
            if result != "pass":
                continue
            who = {"spf": about.get("smtp.mailfrom", ""), "dkim": about.get("header.d") or about.get("header.i", ""),
                   "dmarc": about.get("header.from", domain)}[check]
            if _same_domain(who, domain):
                return "pass"
            if check == "dkim":
                signed_by = who.rsplit("@", 1)[-1]
        if "temperror" in results:
            return None
        return "missing" if set(results) <= {"none"} else "invalid"

    return {c: state(c) for c in CHECKS} | {"signed_by": signed_by}


# --- What to add to DNS -------------------------------------------------------------------

def _txt(name: str) -> list[str] | None:
    """TXT records, [] if there are none, None if DNS did not answer."""
    try:
        return [b"".join(r.strings).decode("utf-8", "replace") for r in dns.resolver.resolve(name, "TXT", lifetime=6)]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.exception.DNSException, UnicodeError):
        return None


def _zone(domain: str) -> str:
    """The part of the name that the customer manages in one DNS page."""
    try:
        return dns.resolver.zone_for_name(domain, lifetime=6).to_text(omit_final_dot=True).lower()
    except (dns.exception.DNSException, UnicodeError):
        return domain


def _record(kind: str, name: str, zone: str, value: str) -> dict:
    """DNS pages ask for the name without the domain; @ stands for the domain itself."""
    short = "@" if name == zone else name.removesuffix("." + zone)
    return {"type": kind, "name": short, "full_name": name, "value": value}


def _version(records: list[str], version: str) -> list[str]:
    return [r for r in records if re.match(rf"\s*{version}\s*(;|\s|$)", r, re.I)]


def spf_with(records: list[str], include: str) -> str:
    """One SPF record that keeps everything the customer has and also allows the provider."""
    words, end = [], []
    for record in records:
        for word in record.split()[1:]:
            last = re.fullmatch(r"[+?~-]?all", word, re.I) or word.lower().startswith("redirect=")
            if last and not end:
                end = [word]
            elif not last and word not in words:
                words.append(word)
    if f"include:{include}" not in [w.lower().lstrip("+") for w in words]:
        words.append(f"include:{include}")
    return " ".join(["v=spf1", *words, *(end or ["~all"])])


def dns_fixes(address: str, host: str, states: dict, signed_by: str = "") -> list[dict]:
    """What the customer has to do for each check that is not a pass. Before the first result
    (state `unchecked`) only what DNS already shows to be missing is listed."""
    if providers.is_free(address):
        return []
    domain = address.rsplit("@", 1)[1].lower()
    provider, zone, out = providers.find(host), _zone(domain), []

    def add(check, text, records=(), remove=()):
        out.append({"check": check, "text": text, "records": list(records), "remove": list(remove)})

    if states["spf"] != "pass":
        found = _txt(domain)
        have = _version(found or [], "v=spf1")
        include = provider.spf if provider else None
        allowed = bool(include) and any(f"include:{include}" in r.lower().split() for r in have)
        if found is None:
            if states["spf"] != "unchecked":
                add("spf", "Your domain’s DNS did not answer. Press Check again later.")
        elif len(have) == 1 and allowed:
            if states["spf"] != "unchecked":
                add("spf", "Your record allows your provider. If you added it today, it can take up to a day to work. "
                           "If not, ask your email provider why SPF does not pass.")
        elif include:
            text = "Add this record." if not have else "Change your SPF record to this. A domain can have only one."
            if len(have) > 1:
                text = "You have more than one SPF record, which does not work. Delete them all and add this one."
            add("spf", text, [_record("TXT", domain, zone, spf_with(have, include))], have)
        elif not have or states["spf"] != "unchecked":
            text = provider.spf_help if provider and provider.spf_help else providers.UNKNOWN_SPF
            add("spf", text + (" Join it with the record you already have, because a domain can have only one." if have else ""), remove=have)

    if states["dkim"] not in ("pass", "unchecked"):
        text = provider.dkim if provider else providers.UNKNOWN_DKIM
        if signed_by:
            text = f"Your emails are signed, but in the name of {signed_by}, not your domain. " + text
        add("dkim", text, [_record("CNAME", f"{name}.{domain}", zone, value)
                           for name, value in (provider.dkim_records if provider else ())])

    if states["dmarc"] != "pass":
        labels, have = domain.split("."), []
        for i in range(max(1, len(labels) - 1)):  # a subdomain uses the record of the domain above it
            found = _txt("_dmarc." + ".".join(labels[i:]))
            have = _version(found or [], "v=dmarc1")
            if have or found is None:
                break
        if found is None:
            if states["dmarc"] != "unchecked":
                add("dmarc", "Your domain’s DNS did not answer. Press Check again later.")
        elif not have:
            add("dmarc", "Add this record.", [_record("TXT", f"_dmarc.{domain}", zone, "v=DMARC1; p=none")])
        elif len(have) > 1:
            add("dmarc", "You have more than one DMARC record, which does not work. Keep one and delete the others.", remove=have)
        elif states["dmarc"] != "unchecked":
            add("dmarc", "You already have a DMARC record. It passes when SPF or DKIM passes for your own domain.")
    return out


# --- The check email ----------------------------------------------------------------------

def send_check(server: smtplib.SMTP, account: SmtpAccount, token: str) -> bool:
    inbox = live().check_inbox_email
    m = EmailMessage(policy=MAIL)
    m["From"] = formataddr((account.from_name, account.from_email))
    m["To"], m["Subject"] = inbox, f"Clivoy domain check {token}"
    m["Message-ID"] = make_msgid(domain=account.from_email.split("@")[1])
    m.set_content("This email lets Clivoy check your domain set-up. You can ignore it.")
    outcome = sender.transmit(server, account.from_email, inbox, m.as_bytes(policy=MAIL))
    return outcome.kind in ("accepted", "unknown")


def start_check(server: smtplib.SMTP, a: SmtpAccount, token: str) -> None:
    """Send the check email and note that we wait for it. The old results stay until the new ones arrive."""
    if not settings().sender_checks:
        a.spf = a.dkim = a.dmarc = "pass"
        a.checked_at = now()
        return
    if not live().check_inbox_ready:
        a.check_problem = "no inbox"
        return
    a.check_sent_at = now()
    sender.space_out(a)
    a.check_waiting = send_check(server, a, token)
    a.check_token, a.check_problem = token, "" if a.check_waiting else "not sent"


def due_checks() -> list[UUID]:
    """Failing addresses are checked again each day, passing ones each week."""
    if not live().check_inbox_ready or not settings().sender_checks:
        return []
    failing = or_(*(getattr(SmtpAccount, c) != "pass" for c in CHECKS))
    with system_session() as s:
        if s.get_one(Control, 1).stop_all:
            return []
        return list(s.scalars(select(SmtpAccount.id).join(Business, Business.id == SmtpAccount.business_id).where(
            SmtpAccount.deleted_at.is_(None), SmtpAccount.status == "ok", ~SmtpAccount.check_waiting, Business.status == "active",
            or_(SmtpAccount.paused_until.is_(None), SmtpAccount.paused_until <= now()),
            or_(SmtpAccount.check_sent_at.is_(None), SmtpAccount.check_sent_at < now() - AGAIN_IF_PASSING,
                failing & (SmtpAccount.check_sent_at < now() - AGAIN_IF_FAILING)))))


def recheck(account_id: UUID) -> None:
    with sender.only_worker(account_id) as mine:
        if not mine or account_id not in due_checks():
            return  # sending right now, or already checked; the next round tries again
        with system_session() as s:
            a = s.get_one(SmtpAccount, account_id)
            if a.next_send_at and a.next_send_at > now():
                return
        try:
            server = sender.connect(a)
        except (OSError, smtplib.SMTPException, Problem) as e:
            sender._connection_failed(account_id, e)
            return
        try:
            with system_session() as s:
                a = s.scalars(select(SmtpAccount).where(SmtpAccount.id == account_id).with_for_update()).one()
                start_check(server, a, secrets.token_hex(12))
                s.commit()
        finally:
            server.close()


def _save(account_id: UUID, token: str, results: dict | None, problem: str = "") -> None:
    with system_session() as s:
        a = s.get_one(SmtpAccount, account_id)
        states = {c: (results or {}).get(c) or getattr(a, c) for c in CHECKS}
        fixes = dns_fixes(a.from_email, a.host, states, results["signed_by"]) if results else None
    with system_session() as s:  # DNS can be slow, so the row is locked only now
        a = s.scalars(select(SmtpAccount).where(SmtpAccount.id == account_id).with_for_update()).one()
        if a.check_token != token or not a.check_waiting:
            return  # the customer changed the address or started a new check meanwhile
        a.check_waiting, a.check_problem = False, problem
        if results:
            for c in CHECKS:
                setattr(a, c, states[c])
            a.checked_at, a.dns_fixes = now(), fixes
        s.commit()


def _folders(box) -> list[str]:
    """The inbox and the spam folder: the emails that need help most are the ones that land in spam."""
    _, rows = box.list()
    spam = [m[1] for r in rows or [] if isinstance(r, bytes)
            and (m := re.match(rb'\([^)]*\\Junk[^)]*\) (?:"[^"]*"|NIL) (.+)$', r, re.I))]
    return ["INBOX", *(x.decode("ascii", "replace").strip() for x in spam)]


def _find(box, folders: list[str], token: str) -> bytes | None:
    for folder in folders:
        if box.select(folder, readonly=True)[0] != "OK":
            continue
        _, hits = box.uid("SEARCH", "SUBJECT", f'"{token}"')
        if hits and hits[0]:
            _, data = box.uid("FETCH", hits[0].split()[-1].decode(), "(BODY.PEEK[HEADER.FIELDS (FROM AUTHENTICATION-RESULTS)])")
            return next((d[1] for d in data if isinstance(d, tuple)), b"")
    return None


def read_checks() -> None:
    c = live()
    with system_session() as s:
        waiting = s.execute(select(SmtpAccount.id, SmtpAccount.check_token, SmtpAccount.from_email, SmtpAccount.check_sent_at)
                            .where(SmtpAccount.check_waiting)).all()
    if not waiting:
        return
    found = {}
    try:
        box = PinnedIMAP(c.check_inbox_imap_host, c.check_inbox_imap_port)
        try:
            box.login(c.check_inbox_username or c.check_inbox_email, c.check_inbox_password)
            folders = _folders(box)
            for account_id, token, _, _ in waiting:
                found[account_id] = _find(box, folders, token)
        finally:
            box.logout()
    except (OSError, imaplib.IMAP4.error, Problem) as e:
        log.error("the check inbox could not be read: %s", e)
    for account_id, token, address, sent_at in waiting:
        raw = found.get(account_id)
        if raw is not None:
            results = read_results(raw, address, c.check_inbox_auth_server)
            if not results:
                log.error("a check email has no result from %s; is CHECK_INBOX_AUTH_SERVER right?", c.check_inbox_auth_server)
            _save(account_id, token, results, "" if results else "no result")
        elif sent_at < now() - GIVE_UP:
            _save(account_id, token, None, "not arrived")
