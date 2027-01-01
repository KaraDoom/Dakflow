"""Reads bounce messages from the customer's inbox, if they connected it.

Headers are read first; the body is fetched only when a message looks like a bounce.
The mailbox is opened read-only, so nothing is marked as read, moved or deleted.
"""
import email
import html
import imaplib
import logging
import re
from dataclasses import dataclass
from email import policy
from uuid import UUID

from sqlalchemy import select

from . import activity, ledger
from .db import system_session
from .errors import Problem
from .models import Send, SmtpAccount
from .net import PinnedIMAP
from .providers import inbox_problem
from .security import decrypt
from .sender import check_bounce_rate, finish, suppress
from .timeutil import now

log = logging.getLogger(__name__)
MAX_PER_RUN = 300
LOOKS_LIKE_BOUNCE = re.compile(
    r"report-type=\"?delivery-status|mailer-daemon|postmaster|x-failed-recipients", re.I)


# These say that the address itself does not work. Every other code can be about the sender, the text or a passing
# problem, so the address is not blocked for it.
DEAD = ("5.1.1", "5.1.2", "5.1.3", "5.1.6", "5.1.10", "5.2.1")
# Codes that say nothing. Then the words decide.
VAGUE = ("", "5.0.0", "5.1.0", "5.3.0", "5.5.0")
NO_SUCH = re.compile(r"\b5\.1\.(1|2|3|10)\b|no such (user|mailbox|recipient|address)|(unknown|invalid) (user|mailbox|recipient)|"
                     r"(user|mailbox|recipient|address|account)\b[^.\n]{0,60}(unknown|not found|does ?n.t exist|does not exist|not exist)", re.I)
NOT_THE_ADDRESS = re.compile(r"spam|policy|reputation|block|spf|dkim|dmarc|sender|authenticat|5\.7\.", re.I)
SPAM = re.compile(r"\bspam|\bJFE0\d+|unsolicited|\bjunk", re.I)
SAYS_WHY = re.compile(r"\b[45]\d\d[ -]|\b[45]\.\d\.\d|reject|refus|block|spam|denied|policy|not found|not exist|unknown|reason|because", re.I)


@dataclass
class Bounce:
    send_id: UUID
    kind: str  # hard | soft
    detail: str


def _words(m) -> str:
    """The reason from the part that is written for people. The returned email itself is never used."""
    for part in m.iter_parts() if m.is_multipart() else []:
        if part.get_content_type().startswith("message/"):
            break
        body = part.get_body(("plain", "html"))
        if body is None:
            continue
        text = body.get_content()
        if body.get_content_subtype() == "html":
            text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script).*?</\1>", " ", text)))
        lines = [" ".join(x.split()) for x in text.splitlines() if x.strip()]
        first = next((n for n, x in enumerate(lines) if SAYS_WHY.search(x)), 0)
        return " ".join(lines[first:first + 4])[:500]
    return ""


def _host(block, header: str) -> str:
    return str(block.get(header, "")).partition(";")[2].strip()[:200]


def _dead(status: str, text: str) -> bool:
    return status in DEAD or status in VAGUE and bool(NO_SUCH.search(text)) and not NOT_THE_ADDRESS.search(text)


def parse(raw: bytes) -> Bounce | None:
    """A failed delivery report about one of our emails, or None."""
    m = email.message_from_bytes(raw, policy=policy.default)
    failed, status, detail, original, near, far = False, "", "", "", "", ""
    for part in m.walk():
        kind = part.get_content_type()
        if kind == "message/delivery-status":
            for block in part.get_payload() if part.is_multipart() else []:
                near = near or _host(block, "Reporting-MTA")
                if str(block.get("Action", "")).strip().lower() == "failed":
                    failed, far = True, _host(block, "Remote-MTA")
                    status = str(block.get("Status", "")).split()[0] if block.get("Status") else ""
                    detail = " ".join(str(block.get("Diagnostic-Code", "")).split())
        elif kind == "message/rfc822" and part.is_multipart():
            original += str(part.get_payload(0).get("X-Clivoy-ID", ""))
        elif kind == "text/rfc822-headers":
            found = re.search(r"^X-Clivoy-ID:\s*(\S+)", part.get_payload(decode=True).decode("utf-8", "replace"), re.M | re.I)
            original += found[1] if found else ""
    if not failed:
        return None
    try:
        send_id = UUID(original.strip())
    except ValueError:
        return None
    if not re.search(r"[a-z]{2,}\W+[a-z]{2,}", detail.partition(";")[2], re.I):  # a bare code explains nothing
        detail = f"{detail} {_words(m)}".strip()
    kind, said = "hard" if _dead(status, detail) else "soft", f"{status} {detail}".strip()
    if kind == "soft" and SPAM.search(said):
        who = f"The recipient’s mail server{far and f' ({far})'} refused" if far else f"The sending mail server{near and f' ({near})'} stopped"
        said = (f"{who} this email as spam. The address itself can be correct. " + (
            "" if far else "It did not reach the recipient’s provider, so ask your own email provider why. ") + f"The server said: {said}")
    return Bounce(send_id, kind, said[:1000])


def apply(business_id: UUID, bounce: Bounce) -> bool:
    with system_session() as s:
        ledger.lock_business(s, business_id)
        send = s.scalar(select(Send).where(Send.id == bounce.send_id, Send.business_id == business_id).with_for_update())
        if not send or send.bounced_at or send.status not in ("accepted", "unknown"):
            return False
        if send.status == "unknown":  # a bounce proves the server had accepted it
            finish(s, send, "accepted", None, "A bounce message shows the server accepted this email")
        send.bounced_at, send.bounce_kind, send.bounce_detail = now(), bounce.kind, bounce.detail
        if bounce.kind == "hard":
            suppress(s, business_id, send.to_email, "hard_bounce")
        s.flush()
        check_bounce_rate(s, send.batch_id)
        s.commit()
        return True


def open_inbox(account: SmtpAccount) -> PinnedIMAP:
    box = PinnedIMAP(account.imap_host, account.imap_port)
    try:
        box.login(account.imap_username, decrypt(account.imap_password_enc))
        ok, _ = box.select("INBOX", readonly=True)
        if ok != "OK":
            raise imaplib.IMAP4.error("The inbox could not be opened")
        return box
    except BaseException:
        box.shutdown()
        raise


def _number(box, name) -> int:
    _, data = box.response(name)
    return int(data[0]) if data and data[0] else 0


def read_new(box, last_uid: int, uidvalidity: int) -> tuple[list[Bounce], int, int]:
    """Bounces after last_uid. The first visit only notes the position, so old mail is never read."""
    validity, following = _number(box, "UIDVALIDITY"), _number(box, "UIDNEXT")
    if validity != uidvalidity:
        return [], max(following - 1, 0), validity
    _, data = box.uid("SEARCH", "UID", f"{last_uid + 1}:*")
    uids = [u for u in map(int, (data[0] or b"").split()) if u > last_uid][:MAX_PER_RUN]
    found = []
    for uid in uids:
        _, head = box.uid("FETCH", str(uid), "(BODY.PEEK[HEADER.FIELDS (FROM CONTENT-TYPE X-FAILED-RECIPIENTS)])")
        header = next((d[1] for d in head if isinstance(d, tuple)), b"").decode("utf-8", "replace")
        if LOOKS_LIKE_BOUNCE.search(header):
            _, body = box.uid("FETCH", str(uid), "(BODY.PEEK[])")
            bounce = parse(next((d[1] for d in body if isinstance(d, tuple)), b""))
            if bounce:
                found.append(bounce)
    return found, uids[-1] if uids else last_uid, validity


def poll_account(account_id: UUID) -> None:
    with system_session() as s:
        account = s.get_one(SmtpAccount, account_id)
    if account.deleted_at or not account.imap_host:
        return
    problem = ""
    try:
        box = open_inbox(account)
        try:
            found, last, validity = read_new(box, account.imap_last_uid, account.imap_uidvalidity)
        finally:
            box.logout()
        for bounce in found:
            apply(account.business_id, bounce)
    except (OSError, imaplib.IMAP4.error, Problem) as e:
        problem = inbox_problem(account.imap_host, e)
    with system_session() as s:
        row = s.get_one(SmtpAccount, account_id)
        if problem:
            if row.imap_status != "failed":
                activity.record(s, "system", "Bounce inbox failed", problem, row.business_id)
            row.imap_status, row.imap_detail = "failed", problem
        else:
            row.imap_status, row.imap_detail = "ok", ""
            if row.imap_uidvalidity != validity:  # the first visit only notes the position
                row.imap_since = now()
            row.imap_last_uid, row.imap_uidvalidity = last, validity
        s.commit()


def inbox_accounts() -> list[UUID]:
    with system_session() as s:
        return list(s.scalars(select(SmtpAccount.id).where(SmtpAccount.imap_host != "", SmtpAccount.deleted_at.is_(None))))
