"""Invitations to an event: who hears about changes, the places, and the reminders."""
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select

from . import activity, ledger, sender
from .config import limits
from .db import system_session
from .errors import Problem
from .models import Business, Invitation, Rsvp, Send
from .timeutil import now


def places_left(s, i: Invitation, but: Rsvp | None = None) -> int | None:
    """None when there is no limit. `but` is a reply that is about to change."""
    if i.capacity is None:
        return None
    q = select(func.coalesce(func.sum(Rsvp.guests), 0)).where(Rsvp.invitation_id == i.id, Rsvp.answer == "yes", Rsvp.waiting.is_(False))
    return i.capacity - s.scalar(q.where(Rsvp.id != but.id) if but else q)


def recipients(s, i: Invitation) -> list[str]:
    """Everyone the host emailed, and everyone who replied with an email address, except those who said no."""
    if not i.id:
        return []
    answers = dict(s.execute(select(Rsvp.contact, Rsvp.answer).where(Rsvp.invitation_id == i.id, Rsvp.contact.contains("@"))).all())
    sent = s.scalars(select(Send.to_email).where(Send.invitation_id == i.id, Send.kind == "invitation", Send.status.in_(["accepted", "unknown"]),
                                                 Send.bounced_at.is_(None)).order_by(Send.created_at, Send.id))
    everyone = dict.fromkeys([*sent, *sorted(answers)])
    return [e for e in everyone if answers.get(e) != "no"]


def last_account(s, i: Invitation) -> UUID | None:
    return i.remind_from or s.scalar(select(Send.smtp_account_id).where(Send.invitation_id == i.id).order_by(Send.created_at.desc()).limit(1))


def queue(s, i: Invitation, account_id: UUID | None, kind: str, message: str, wanted: list[str]) -> int:
    """The business must be locked."""
    account = sender.usable_account(s, account_id)
    blocked = sender.blocked_emails(s, i.business_id, wanted)
    emails = [e for e in wanted if e not in blocked]
    if len(emails) > limits()["invitation_max_emails"]:
        raise Problem(f"More than {limits()['invitation_max_emails']} guests would get this email. Contact us.", 409)
    if emails:
        sender.queue(s, account, [{"kind": kind, "invitation_id": i.id, "to_email": e, "message": message} for e in emails])
    return len(emails)


def send_reminders() -> list[UUID]:
    """Queue the reminders that are due. Each one is marked in the same step, so it is never queued twice. One that
    could not be queued, for example without emails left, is not tried again, and the host sees why."""
    accounts = set()
    with system_session() as s:
        ids = s.execute(select(Invitation.id, Invitation.business_id).where(
            Invitation.starts_at > now(), Invitation.starts_at < now() + timedelta(days=29), Invitation.cancelled_at.is_(None),
            Invitation.taken_down_at.is_(None), func.jsonb_array_length(Invitation.reminders) > 0)).all()
        for id, business_id in ids:
            ledger.lock_business(s, business_id)
            i = s.get_one(Invitation, id, populate_existing=True)
            due = [m for m in i.reminders if m not in i.reminded and i.starts_at - timedelta(minutes=m) <= now() < i.starts_at]
            biz = s.get_one(Business, business_id, populate_existing=True)
            if not due or i.cancelled_at or i.taken_down_at or biz.status != "active" or "invitations" in biz.features_off:
                s.rollback()
                continue
            i.reminded = [*i.reminded, *due]
            try:
                with s.begin_nested():
                    if queue(s, i, i.remind_from, "event_remind", "", recipients(s, i)):
                        accounts.add(i.remind_from)
                i.remind_problem = ""
            except Problem as e:
                i.remind_problem = e.message
                activity.record(s, "system", "Event reminder not sent", e.message, business_id)
            s.commit()
    return list(accounts)


def over(s, x: Send) -> str | None:
    """Why an email about an event must not go out any more."""
    i = s.get_one(Invitation, x.invitation_id)
    if x.kind != "event_cancel" and (i.cancelled_at or x.kind != "invitation" and i.starts_at <= now()):
        return "Not sent: the event was cancelled" if i.cancelled_at else "Not sent: the event had already started"
    return None
