"""Sends queued emails, one at a time per SMTP account.

A send is claimed in the database (queued -> sending) before anything goes to the server.
If the process dies or the connection drops while the server is deciding, the send becomes
`unknown` and is never repeated automatically.
"""
import logging
import re
import smtplib
import time
from dataclasses import dataclass
from datetime import timedelta
from email.utils import make_msgid
from uuid import UUID, uuid4

from sqlalchemy import case, func, or_, select, text

from . import activity, ledger
from .config import limits
from .db import engine, system_session
from .errors import Problem
from .messages import build
from .models import Allowance, Appointment, Batch, Business, Control, Invoice, ProposalVersion, Send, SmtpAccount, Suppression
from .net import PinnedSMTP
from .security import decrypt
from .timeutil import day_start, next_day_start, now

log = logging.getLogger(__name__)

TOO_LATE = "Not sent: the appointment had already started"
EXPIRED = "Not sent: the proposal had already expired"
MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=10)
QUOTA = re.compile(r"5\.4\.5|daily.{0,30}(limit|quota)|sending (limit|quota)|quota exceeded", re.I)
BAD_ADDRESS = re.compile(r"\b5\.1\.(1|2|3|10)\b")


@dataclass
class Outcome:
    kind: str  # accepted | rejected | retry | unknown | quota
    code: int | None = None
    response: str = ""
    bad_address: bool = False


def _text(raw) -> str:
    return (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))[:1000]


def _classify(code: int, raw, recipient_step=False) -> Outcome:
    message = _text(raw)
    if QUOTA.search(message):
        return Outcome("quota", code, message)
    if 400 <= code < 500:
        return Outcome("retry", code, message)
    bad = recipient_step and bool(BAD_ADDRESS.search(message))
    return Outcome("rejected", code, message, bad)


def transmit(server: smtplib.SMTP, sender: str, recipient: str, data: bytes) -> Outcome:
    """One email over an open connection. Only an error after the server agreed to take the
    message is `unknown`; before that point nothing can have been sent."""
    try:
        code, raw = server.mail(sender)
        if code != 250:
            server.rset()
            return _classify(code, raw)
        code, raw = server.rcpt(recipient)
        if code not in (250, 251):
            server.rset()
            return _classify(code, raw, recipient_step=True)
        code, raw = server.docmd("data")
        if code != 354:
            server.rset()
            return _classify(code, raw)
    except (OSError, smtplib.SMTPException) as e:
        return Outcome("retry", None, f"Connection lost before sending: {_text(e)}")
    try:
        body = re.sub(rb"(?m)^\.", b"..", data)
        if not body.endswith(b"\r\n"):
            body += b"\r\n"
        server.send(body + b".\r\n")
        code, raw = server.getreply()
    except (OSError, smtplib.SMTPException) as e:
        return Outcome("unknown", None, f"Connection lost before the server answered: {_text(e)}")
    return Outcome("accepted", code, _text(raw)) if 200 <= code < 300 else _classify(code, raw)


def refresh_invoice_status(s, invoice_id: UUID) -> None:
    states = set(s.scalars(select(Send.status).where(Send.invoice_id == invoice_id)))
    invoice = s.get_one(Invoice, invoice_id)
    for state, status in (("queued", "queued"), ("sending", "queued"), ("unknown", "unknown"),
                          ("accepted", "sent"), ("failed", "failed")):
        if state in states:
            invoice.status = status
            return
    invoice.status = "draft"  # nothing was sent, or it was cancelled in time


def refresh_proposal_status(s, version_id: UUID) -> None:
    """If no email got out, the version is a draft again, and its page closes. An answer always stays."""
    v = s.get_one(ProposalVersion, version_id)
    if v.status in ("draft", "sent"):
        out = s.scalar(select(Send.id).where(Send.proposal_version_id == version_id,
                                             Send.status.not_in(["failed", "cancelled"])).limit(1))
        v.status = "sent" if out else "draft"


def sent_today(s, column, value) -> int:
    return s.scalar(select(func.count()).select_from(Send).where(
        column == value, Send.claimed_at >= day_start(), Send.status.in_(["sending", "accepted", "unknown"])))


def finish(s, send: Send, status: str, code=None, response="") -> None:
    """Record a final result and settle the count. The business must be locked."""
    send.status, send.server_code, send.server_response = status, code, response
    send.finished_at = now()
    s.flush()
    if status != "unknown":
        ledger.settle(s, send.business_id, send.id, accepted=status == "accepted")
    if send.invoice_id:
        refresh_invoice_status(s, send.invoice_id)
    if send.proposal_version_id:
        refresh_proposal_status(s, send.proposal_version_id)


def queue(s, account: SmtpAccount, sends: list[dict]) -> Batch:
    """Queue emails as one batch and hold one email for each. The business must be locked."""
    usable_account(s, account.id)
    batch = Batch(id=uuid4(), business_id=account.business_id, smtp_account_id=account.id, size=len(sends))
    s.add(batch)
    s.flush()
    domain = account.from_email.split("@")[1]
    rows = [Send(id=uuid4(), business_id=account.business_id, batch_id=batch.id, smtp_account_id=account.id,
                 message_id=make_msgid(domain=domain), **values) for values in sends]
    s.add_all(rows)
    s.flush()
    ledger.hold(s, account.business_id, [x.id for x in rows])
    return batch


def blocked_emails(s, business_id: UUID, emails) -> dict[str, str]:
    """Addresses that must not be emailed, and why."""
    return dict(s.execute(select(Suppression.email, Suppression.reason).where(
        Suppression.business_id == business_id, Suppression.email.in_(set(emails)))).all())


def usable_account(s, account_id: UUID | None) -> SmtpAccount:
    account = s.get(SmtpAccount, account_id) if account_id else None
    if not account or account.deleted_at:
        raise Problem("Choose an email account to send from.", 404)
    if account.status != "ok":
        raise Problem("Test this email account before sending with it.", 409)
    return account


def suppress(s, business_id, email, reason) -> None:
    exists = s.scalar(select(Suppression.id).where(
        Suppression.business_id == business_id, Suppression.email == email.lower()))
    if not exists:
        s.add(Suppression(business_id=business_id, email=email.lower(), reason=reason))
        s.flush()


def check_bounce_rate(s, batch_id: UUID) -> None:
    batch = s.scalars(select(Batch).where(Batch.id == batch_id).with_for_update()).one()
    if batch.bounce_override or batch.paused_reason:
        return
    accepted, bounced, rejected = s.execute(select(
        func.count().filter(Send.status == "accepted"),
        func.count().filter(Send.bounced_at.is_not(None)),
        func.count().filter(Send.rejected_address)).where(Send.batch_id == batch_id)).one()
    if accepted < limits()["bounce_min_accepted"]:
        return
    if (bounced + rejected) * 100 > limits()["bounce_pause_percent"] * (accepted + rejected):
        waiting = s.scalar(select(func.count()).select_from(Send).where(
            Send.batch_id == batch_id, Send.status == "queued"))
        if waiting:
            batch.paused_reason = "bounces"
            activity.record(s, "system", "Batch paused",
                            f"{bounced + rejected} of {accepted + rejected} emails bounced", batch.business_id)


def claim(account_id: UUID) -> UUID | None:
    """Take the next email for this account, or None if nothing may be sent now."""
    with system_session() as s:
        while True:
            control = s.scalars(select(Control).with_for_update(read=True)
                                .execution_options(populate_existing=True)).one()
            account = s.scalars(select(SmtpAccount).where(SmtpAccount.id == account_id)
                                .execution_options(populate_existing=True)).one()
            biz = ledger.lock_business(s, account.business_id)
            if control.stop_all or biz.status != "active" or account.status != "ok":
                return None
            if account.paused_until and account.paused_until > now():
                return None
            send = s.scalar(
                select(Send).join(Batch, Batch.id == Send.batch_id)
                .where(Send.smtp_account_id == account_id, Send.status == "queued", Batch.paused_reason == "",
                       (Send.not_before.is_(None)) | (Send.not_before <= now()))
                # Reminders have a deadline, so they go first.
                .order_by(case((Send.kind == "reminder", 0), else_=1), Send.created_at, Send.id).limit(1).with_for_update(of=Send, skip_locked=True))
            if not send:
                return None
            if send.kind == "reminder" and s.get_one(Appointment, send.appointment_id).starts_at <= now():
                finish(s, send, "failed", response=TOO_LATE)
                s.commit()
                continue
            if send.kind == "proposal" and s.get_one(ProposalVersion, send.proposal_version_id).expires_at <= now():
                finish(s, send, "failed", response=EXPIRED)
                s.commit()
                continue
            if sent_today(s, Send.business_id, biz.id) >= biz.daily_limit:
                return None
            if sent_today(s, Send.smtp_account_id, account_id) >= account.daily_limit:
                account.paused_until, account.pause_reason = next_day_start(), "daily limit"
                s.commit()
                return None
            blocked = blocked_emails(s, biz.id, [send.to_email]).get(send.to_email)
            if blocked:
                finish(s, send, "failed", response="Not sent: this person "
                       + ("opted out of your emails" if blocked == "opt_out" else "has an address that bounced before"))
                s.commit()
                continue
            send.status, send.claimed_at, send.attempts = "sending", now(), send.attempts + 1
            account.pause_reason, account.paused_until = "", None
            s.commit()
            return send.id


def apply_outcome(send_id: UUID, outcome: Outcome) -> None:
    with system_session() as s:
        business_id = s.scalar(select(Send.business_id).where(Send.id == send_id))
        ledger.lock_business(s, business_id)
        send = s.scalars(select(Send).where(Send.id == send_id).with_for_update()).one()
        if send.status not in ("sending", "unknown"):
            return
        if outcome.kind in ("accepted", "unknown"):
            finish(s, send, outcome.kind, outcome.code, outcome.response)
        elif outcome.kind == "quota":
            send.status, send.server_code, send.server_response = "queued", outcome.code, outcome.response
            send.attempts -= 1
            account = s.get_one(SmtpAccount, send.smtp_account_id)
            account.paused_until, account.pause_reason = next_day_start(), "daily limit"
        elif outcome.kind == "retry" and send.attempts < MAX_ATTEMPTS:
            send.status, send.server_code, send.server_response = "queued", outcome.code, outcome.response
            send.not_before = now() + timedelta(minutes=15 * send.attempts)
        else:
            send.rejected_address = outcome.bad_address
            finish(s, send, "failed", outcome.code, outcome.response)
            if outcome.bad_address:
                suppress(s, business_id, send.to_email, "hard_bounce")
        s.flush()
        check_bounce_rate(s, send.batch_id)
        s.commit()


def connect(account: SmtpAccount) -> PinnedSMTP:
    server = PinnedSMTP(account.host, account.port, account.security)
    try:
        server.ehlo_or_helo_if_needed()
        if account.username:
            server.login(account.username, decrypt(account.password_enc))
        return server
    except BaseException:
        server.close()
        raise


def _connection_failed(account_id: UUID, error: Exception) -> None:
    with system_session() as s:
        account = s.get_one(SmtpAccount, account_id)
        if isinstance(error, smtplib.SMTPAuthenticationError):
            account.status = "failed"
            account.status_detail = f"The server refused the username or password: {_text(error.smtp_error)}"
        elif isinstance(error, Problem):
            account.status, account.status_detail = "failed", error.message
        else:
            account.paused_until, account.pause_reason = now() + timedelta(minutes=10), "server not reachable"
            account.status_detail = _text(error)
        activity.record(s, "system", "SMTP connection failed", account.status_detail, account.business_id)
        s.commit()


def has_work(account_id: UUID) -> bool:
    with system_session() as s:
        return bool(s.scalar(select(Send.id).join(Batch, Batch.id == Send.batch_id).where(
            Send.smtp_account_id == account_id, Send.status == "queued", Batch.paused_reason == "",
            (Send.not_before.is_(None)) | (Send.not_before <= now())).limit(1)))


def run_account(account_id: UUID, seconds: float = 50) -> bool:
    """Work through one account's queue. Returns True if there may be more to do."""
    lock_key = account_id.int & 0x7FFFFFFFFFFFFFFF
    deadline = time.monotonic() + seconds
    server = None
    with engine().connect() as holder:
        if not holder.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key}):
            return False
        holder.commit()
        try:
            while time.monotonic() < deadline:
                if not has_work(account_id):
                    return False
                if server is None:
                    with system_session() as s:
                        account = s.get_one(SmtpAccount, account_id)
                        control = s.get_one(Control, 1)
                        paused = account.paused_until and account.paused_until > now()
                        if control.stop_all or paused or account.status != "ok":
                            return False
                    try:
                        server = connect(account)
                    except (OSError, smtplib.SMTPException, Problem) as e:
                        _connection_failed(account_id, e)
                        return False
                send_id = claim(account_id)
                if send_id is None:
                    return False
                try:
                    with system_session() as s:
                        send = s.get_one(Send, send_id)
                        data = build(s, account, send)
                        recipient = send.to_email
                except Exception as e:  # nothing has reached the server yet
                    log.exception("could not prepare send %s", send_id)
                    apply_outcome(send_id, Outcome("rejected", None, f"Could not prepare the email: {type(e).__name__}"))
                    continue
                outcome = transmit(server, account.from_email, recipient, data)
                apply_outcome(send_id, outcome)
                if outcome.code is None:
                    server.close()
                    server = None
            return True
        finally:
            if server is not None:
                try:
                    server.quit()
                except (OSError, smtplib.SMTPException):
                    server.close()
            holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})
            holder.commit()


def mark_stuck() -> int:
    """A send left in `sending` means the worker died. Nobody can know if it went out."""
    with system_session() as s:
        stuck = s.execute(select(Send.id).where(
            Send.status == "sending", Send.claimed_at < now() - STUCK_AFTER)).scalars().all()
    for send_id in stuck:
        apply_outcome(send_id, Outcome("unknown", None, "Sending was interrupted before the server answered"))
    return len(stuck)


def drop_late_reminders() -> int:
    """Reminders that were still waiting (stopped, paused or over a limit) when the appointment began."""
    with system_session() as s:
        late = s.execute(select(Send.id, Send.business_id).join(Appointment, Appointment.id == Send.appointment_id).where(
            Send.kind == "reminder", Send.status == "queued", Appointment.starts_at <= now())).all()
        for send_id, business_id in late:
            ledger.lock_business(s, business_id)
            send = s.scalars(select(Send).where(Send.id == send_id).with_for_update()
                             .execution_options(populate_existing=True)).one()
            if send.status == "queued":
                finish(s, send, "failed", response=TOO_LATE)
            s.commit()
    return len(late)


def drop_expired_proposals() -> int:
    """Proposals that were still waiting (stopped, paused or over a limit) when they expired."""
    with system_session() as s:
        late = s.execute(select(Send.id, Send.business_id).join(ProposalVersion, ProposalVersion.id == Send.proposal_version_id).where(
            Send.status == "queued", ProposalVersion.expires_at <= now())).all()
        for send_id, business_id in late:
            ledger.lock_business(s, business_id)
            send = s.scalars(select(Send).where(Send.id == send_id).with_for_update()
                             .execution_options(populate_existing=True)).one()
            if send.status == "queued":
                finish(s, send, "failed", response=EXPIRED)
            s.commit()
    return len(late)


def resolve_unknown(s, send: Send, was_sent: bool) -> None:
    """The customer checked and tells us what happened. The business must be locked."""
    if send.status != "unknown":
        raise Problem("This email already has a result.", 409)
    finish(s, send, "accepted" if was_sent else "failed", None,
           "Marked as sent by you" if was_sent else "Marked as not sent by you")


def due_accounts() -> list[UUID]:
    with system_session() as s:
        return list(s.scalars(
            select(Send.smtp_account_id).join(SmtpAccount, SmtpAccount.id == Send.smtp_account_id)
            .where(Send.status == "queued", SmtpAccount.status == "ok", or_(Send.not_before.is_(None), Send.not_before <= now()),
                   (SmtpAccount.paused_until.is_(None)) | (SmtpAccount.paused_until <= now())).distinct()))


def usage_warnings() -> list[tuple[str, str, int]]:
    """Businesses that crossed the warning level this month and have not been told yet."""
    out = []
    with system_session() as s:
        ids = list(s.scalars(select(Business.id).where(Business.status == "active")))
        for business_id in ids:
            biz = ledger.lock_business(s, business_id)
            ledger.refresh(s, business_id)
            u = ledger.usage(s, business_id)
            if u.plan_name and u.percent >= limits()["warn_percent"]:
                current = s.scalar(select(Allowance).where(
                    Allowance.business_id == business_id, Allowance.kind == "plan",
                    Allowance.valid_from == u.period_start))
                if current and not current.warned_at:
                    current.warned_at = now()
                    out.append((biz.email, biz.name, u.left))
            s.commit()
    return out
