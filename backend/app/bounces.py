"""Reads bounce messages from the customer's inbox, if they connected it.

Headers are read first; the body is fetched only when a message looks like a bounce.
The mailbox is opened read-only, so nothing is marked as read, moved or deleted.
"""
import email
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
from .security import decrypt
from .sender import check_bounce_rate, finish, suppress
from .timeutil import now

log = logging.getLogger(__name__)
MAX_PER_RUN = 300
LOOKS_LIKE_BOUNCE = re.compile(
    r"report-type=\"?delivery-status|mailer-daemon|postmaster|x-failed-recipients", re.I)


@dataclass
class Bounce:
    send_id: UUID
    kind: str  # hard | soft
    detail: str


def parse(raw: bytes) -> Bounce | None:
    """A failed delivery report about one of our emails, or None."""
    m = email.message_from_bytes(raw, policy=policy.default)
    failed, status, detail, original = False, "", "", ""
    for part in m.walk():
        kind = part.get_content_type()
        if kind == "message/delivery-status":
            for block in part.get_payload() if part.is_multipart() else []:
                if str(block.get("Action", "")).strip().lower() == "failed":
                    failed = True
                    status = str(block.get("Status", "")).split()[0] if block.get("Status") else ""
                    detail = " ".join(str(block.get("Diagnostic-Code", "")).split())
        elif kind == "message/rfc822" and part.is_multipart():
            original += str(part.get_payload(0).get("X-DakFlow-ID", ""))
        elif kind == "text/rfc822-headers":
            found = re.search(r"^X-DakFlow-ID:\s*(\S+)", part.get_payload(decode=True).decode("utf-8", "replace"), re.M | re.I)
            original += found[1] if found else ""
    if not failed:
        return None
    try:
        send_id = UUID(original.strip())
    except ValueError:
        return None
    # 5.2.2 is a full mailbox and 5.7.x is a policy or spam block: the address itself may be fine.
    hard = status.startswith("5.") and not status.startswith(("5.2.2", "5.7."))
    return Bounce(send_id, "hard" if hard else "soft", f"{status} {detail}".strip()[:1000])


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
        problem = str(e)[:300]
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
