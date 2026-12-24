"""SPF and DMARC come from DNS. DKIM cannot be found from DNS alone, so a check email is sent
to DakFlow's own inbox and the receiving server's verdict is read there."""
import email
import re
import smtplib
from datetime import timedelta
from email import policy
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import dns.exception
import dns.resolver
from sqlalchemy import select

from .config import settings
from .db import system_session
from .models import SmtpAccount
from .net import PinnedIMAP
from .sender import transmit
from .timeutil import now


def _txt(name: str) -> list[str] | None:
    """TXT records, [] if there are none, None if DNS did not answer."""
    try:
        return [b"".join(r.strings).decode("utf-8", "replace") for r in dns.resolver.resolve(name, "TXT", lifetime=6)]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.exception.DNSException, UnicodeError):
        return None


def _result(records, prefix) -> str:
    if records is None:
        return "unchecked"
    found = [r for r in records if r.lower().replace(" ", "").startswith(prefix)]
    return "missing" if not found else "pass" if len(found) == 1 else "invalid"


def check_dns(domain: str) -> tuple[str, str]:
    spf = _result(_txt(domain), "v=spf1")
    labels, dmarc = domain.split("."), "missing"
    for i in range(max(1, len(labels) - 1)):
        dmarc = _result(_txt("_dmarc." + ".".join(labels[i:])), "v=dmarc1")
        if dmarc != "missing":
            break
    return spf, dmarc


def send_probe(server: smtplib.SMTP, account: SmtpAccount) -> str:
    """Returns the new dkim state."""
    inbox = settings().check_inbox_email
    if not inbox:
        return "unchecked"
    m = EmailMessage()
    m["From"] = formataddr((account.from_name, account.from_email))
    m["To"], m["Subject"] = inbox, f"DakFlow domain check {account.check_token}"
    m["Message-ID"] = make_msgid(domain=account.from_email.split("@")[1])
    m.set_content("This email lets DakFlow check your domain set-up. You can ignore it.")
    outcome = transmit(server, account.from_email, inbox, m.as_bytes(policy=policy.SMTP))
    return "waiting" if outcome.kind in ("accepted", "unknown") else "unchecked"


def read_verdict(raw: bytes) -> str:
    """Only the topmost Authentication-Results header is trusted: our own mail server adds it last."""
    header = email.message_from_bytes(raw, policy=policy.default).get("Authentication-Results", "")
    found = re.search(r"\bdkim=(\w+)", str(header), re.I)
    return "missing" if not found or found[1].lower() == "none" else "pass" if found[1].lower() == "pass" else "invalid"


def poll_probes() -> None:
    c = settings()
    with system_session() as s:
        waiting = s.scalars(select(SmtpAccount).where(SmtpAccount.dkim == "waiting")).all()
        if not waiting:
            return
        if c.check_inbox_imap_host:
            box = PinnedIMAP(c.check_inbox_imap_host, c.check_inbox_imap_port)
            try:
                box.login(c.check_inbox_username, c.check_inbox_password)
                box.select("INBOX", readonly=True)
                for a in waiting:
                    _, hits = box.uid("SEARCH", "SUBJECT", f'"{a.check_token}"')
                    if hits and hits[0]:
                        _, data = box.uid("FETCH", hits[0].split()[-1].decode(),
                                          "(BODY.PEEK[HEADER.FIELDS (AUTHENTICATION-RESULTS)])")
                        raw = next((d[1] for d in data if isinstance(d, tuple)), b"")
                        a.dkim, a.checked_at = read_verdict(raw), now()
            finally:
                box.logout()
        for a in waiting:
            if a.dkim == "waiting" and a.checked_at and a.checked_at < now() - timedelta(minutes=30):
                a.dkim = "unchecked"
        s.commit()
