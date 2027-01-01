"""Sends queued emails, one at a time per SMTP account.

A send is claimed in the database (queued -> sending) before anything goes to the server.
If the process dies or the connection drops while the server is deciding, the send becomes
`unknown` and is never repeated automatically.
"""
import logging
import random
import re
import smtplib
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from email.utils import make_msgid
from uuid import UUID, uuid4

from sqlalchemy import and_, case, func, or_, select, text

from . import activity, ledger, pace
from .config import limits
from .db import engine, system_session
from .errors import Problem
from .messages import build
from .models import Allowance, Appointment, Batch, Business, Control, Invoice, ProposalVersion, Send, SmtpAccount, Suppression
from .net import PinnedSMTP
from .providers import refused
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


def _gap() -> timedelta:
    low, high = limits()["send_gap_min_seconds"], limits()["send_gap_max_seconds"]
    return timedelta(seconds=random.uniform(low, max(low, high)))


def space_out(account: SmtpAccount) -> None:
    """The next email from this address waits a random time from now."""
    account.last_send_at = now()
    account.next_send_at = account.last_send_at + _gap()


def _seconds_to_wait(account: SmtpAccount, reminder: bool) -> float:
    """Reminders skip the random wait, but never leave in one burst."""
    if reminder:
        ready = account.last_send_at and account.last_send_at + timedelta(seconds=limits()["send_gap_min_seconds"])
        if ready and account.next_send_at:
            ready = min(ready, account.next_send_at)
    else:
        ready = account.next_send_at
    return max(0.0, (ready - now()).total_seconds()) if ready else 0.0


def reminders_today(s, column, value) -> int:
    """Reminders that still have to go out before midnight. New emails must leave room for them."""
    return s.scalar(select(func.count()).select_from(Send).join(Batch, Batch.id == Send.batch_id).where(
        column == value, Send.kind == "reminder", Send.status == "queued", Batch.paused_reason == "",
        or_(Send.not_before.is_(None), Send.not_before < next_day_start())))


def today_left(s, biz: Business, account: SmtpAccount) -> int:
    """How many more emails can still be queued on this account and go out today. Reminders are not limited by this."""
    if biz.daily_limit == 0 or account.paused_until and account.paused_until > now():
        return 0
    room = min(limit - sent_today(s, column, value) - reminders_today(s, column, value) for limit, column, value in (
        (pace.account_limit(biz, account), Send.smtp_account_id, account.id), (pace.business_limit(s, biz), Send.business_id, biz.id)))
    waiting = s.scalar(select(func.count()).select_from(Send).where(
        Send.smtp_account_id == account.id, Send.status == "queued", Send.kind != "reminder"))
    return max(0, room - waiting)


def holding(s, biz: Business, account: SmtpAccount) -> dict | None:
    """Why nothing leaves from this account now, and until when if that is known. None if emails can go out."""
    if biz.status != "active" or biz.daily_limit == 0 or s.get_one(Control, 1).stop_all:
        return {"why": "stopped", "until": None}
    if account.status != "ok":
        return {"why": "account", "until": None}
    if account.paused_until and account.paused_until > now():
        return {"why": "limit" if account.pause_reason == "daily limit" else "server", "until": account.paused_until}
    for limit, column, value in ((pace.account_limit(biz, account), Send.smtp_account_id, account.id),
                                 (pace.business_limit(s, biz), Send.business_id, biz.id)):
        if sent_today(s, column, value) + reminders_today(s, column, value) >= limit:
            return {"why": "limit", "until": next_day_start()}
    return None


def waiting_for(s, send: Send) -> dict | None:
    """For the screens: why an email is still queued. Each account is looked up once per request."""
    if send.status != "queued":
        return None
    if s.get_one(Batch, send.batch_id).paused_reason:
        return {"why": "bounces", "until": None}
    known = s.info.setdefault("holding", {})
    if send.smtp_account_id not in known:
        known[send.smtp_account_id] = holding(s, s.get_one(Business, send.business_id), s.get_one(SmtpAccount, send.smtp_account_id))
    held = known[send.smtp_account_id]
    if held and send.kind == "reminder" and (held["why"] == "limit" and held["until"] != s.get_one(SmtpAccount, send.smtp_account_id).paused_until):
        return None  # reminders pass our own limit
    return held


def claim(account_id: UUID, take: bool = True) -> UUID | float | None:
    """Take the next email for this account. Returns its id, the seconds to wait if it is too soon, or None if
    nothing may be sent now. With take=False it only looks, so nobody signs in to a mail server for nothing."""
    with system_session() as s:
        while True:
            control = s.scalars(select(Control).with_for_update(read=True)
                                .execution_options(populate_existing=True)).one()
            business_id = s.scalar(select(SmtpAccount.business_id).where(SmtpAccount.id == account_id))
            if not business_id:
                return None  # the customer was deleted
            biz = ledger.lock_business(s, business_id)
            account = s.scalars(select(SmtpAccount).where(SmtpAccount.id == account_id)
                                .execution_options(populate_existing=True)).one()
            if control.stop_all or biz.status != "active" or account.status != "ok":
                return None
            if account.paused_until and account.paused_until > now():
                return None
            send = s.scalar(
                select(Send).join(Batch, Batch.id == Send.batch_id)
                .where(Send.smtp_account_id == account_id, Send.status == "queued", Batch.paused_reason == "",
                       (Send.not_before.is_(None)) | (Send.not_before <= now()))
                # Reminders have a deadline, so they go first. Then other appointment emails: a client who just
                # booked must not wait behind hundreds of invoices. Bulk emails go last.
                .order_by(case((Send.kind == "reminder", 0), (Send.appointment_id.is_not(None), 1), (Send.kind == "mailing", 3), else_=2), Send.created_at, Send.id).limit(1).with_for_update(of=Send, skip_locked=True))
            if not send:
                return None
            reminder = send.kind == "reminder"
            if reminder and s.get_one(Appointment, send.appointment_id).starts_at <= now():
                finish(s, send, "failed", response=TOO_LATE)
                s.commit()
                continue
            if send.kind == "proposal" and s.get_one(ProposalVersion, send.proposal_version_id).expires_at <= now():
                finish(s, send, "failed", response=EXPIRED)
                s.commit()
                continue
            if send.invitation_id:
                from .events import over
                if why := over(s, send):
                    finish(s, send, "failed", response=why)
                    s.commit()
                    continue
            blocked = blocked_emails(s, biz.id, [send.to_email]).get(send.to_email)
            if blocked:
                finish(s, send, "failed", response="Not sent: this person "
                       + ("opted out of your emails" if blocked == "opt_out" else "has an address that bounced before"))
                s.commit()
                continue
            used = sent_today(s, Send.smtp_account_id, account_id)
            if used >= account.daily_limit:  # the provider's own limit holds for every email
                account.paused_until, account.pause_reason = next_day_start(), "daily limit"
                s.commit()
                return None
            if biz.daily_limit == 0:
                return None
            if not reminder and (
                    used + reminders_today(s, Send.smtp_account_id, account_id) >= pace.account_limit(biz, account)
                    or sent_today(s, Send.business_id, biz.id) + reminders_today(s, Send.business_id, biz.id)
                    >= pace.business_limit(s, biz)):
                return None  # not a pause: reminders may still go
            wait = _seconds_to_wait(account, reminder)
            if wait or not take:
                return wait
            send.status, send.claimed_at, send.attempts = "sending", now(), send.attempts + 1
            account.pause_reason, account.paused_until = "", None
            space_out(account)  # saved before anything is sent, so a restart cannot skip the wait
            s.commit()
            return send.id


def apply_outcome(send_id: UUID, outcome: Outcome) -> None:
    with system_session() as s:
        business_id = s.scalar(select(Send.business_id).where(Send.id == send_id))
        if not business_id:
            return  # the customer was deleted
        ledger.lock_business(s, business_id)
        send = s.scalars(select(Send).where(Send.id == send_id).with_for_update()).one()
        if send.status not in ("sending", "unknown"):
            return
        account = s.get_one(SmtpAccount, send.smtp_account_id)
        if send.status == "sending":
            space_out(account)  # a slow server must not eat up the wait
        if outcome.kind in ("accepted", "unknown"):
            finish(s, send, outcome.kind, outcome.code, outcome.response)
        elif outcome.kind == "quota":
            send.status, send.server_code, send.server_response = "queued", outcome.code, outcome.response
            send.attempts -= 1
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
            account.status_detail = refused(account.host, error.smtp_error)
        elif isinstance(error, Problem):
            account.status, account.status_detail = "failed", error.message
        else:
            account.paused_until, account.pause_reason = now() + timedelta(minutes=10), "server not reachable"
            account.status_detail = _text(error)
        activity.record(s, "system", "SMTP connection failed", account.status_detail, account.business_id)
        s.commit()


@contextmanager
def only_worker(account_id: UUID):
    """True for one worker at a time per account. The lock goes away if the worker dies."""
    lock_key = account_id.int & 0x7FFFFFFFFFFFFFFF
    with engine().connect() as holder:
        mine = holder.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key})
        holder.commit()
        try:
            yield mine
        finally:
            if mine:
                holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})
                holder.commit()


def run_account(account_id: UUID, seconds: float = 50) -> float | None:
    """Send the next email of this account, and more while no wait is needed. A wait is not spent here, because
    it would keep the worker from other customers. Returns the seconds until the next email, or None if there
    is nothing to plan. Only a run that sent something plans the next one, so runs never pile up."""
    deadline = time.monotonic() + seconds
    server, sent = None, False
    with only_worker(account_id) as mine:
        if not mine:
            return None
        try:
            while time.monotonic() < deadline:
                wait = claim(account_id, take=False)
                if wait is None or wait > 0:
                    return wait if sent else None
                if server is None:
                    with system_session() as s:
                        account = s.get_one(SmtpAccount, account_id)
                    try:
                        server = connect(account)
                    except (OSError, smtplib.SMTPException, Problem) as e:
                        _connection_failed(account_id, e)
                        return None
                send_id = claim(account_id)
                if not isinstance(send_id, UUID):
                    return send_id if sent else None
                sent = True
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
            return 0.0
        finally:
            if server is not None:
                try:
                    server.quit()
                except (OSError, smtplib.SMTPException):
                    server.close()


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
    soonest = now() - timedelta(seconds=limits()["send_gap_min_seconds"])
    with system_session() as s:
        return list(s.scalars(
            select(Send.smtp_account_id).join(SmtpAccount, SmtpAccount.id == Send.smtp_account_id)
            .where(Send.status == "queued", SmtpAccount.status == "ok", or_(Send.not_before.is_(None), Send.not_before <= now()),
                   (SmtpAccount.paused_until.is_(None)) | (SmtpAccount.paused_until <= now()),
                   or_(SmtpAccount.next_send_at.is_(None), SmtpAccount.next_send_at <= now(),
                       and_(Send.kind == "reminder", SmtpAccount.last_send_at <= soonest))).distinct()))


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
