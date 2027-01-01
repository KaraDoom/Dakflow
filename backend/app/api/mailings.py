"""Bulk sending: the same email to many people, one email each."""
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select

from .. import activity, bulk
from ..invoicing import once
from ..models import Business, Mailing, Send
from ..tasks import send_account
from .business import Key, send_row
from .common import BusinessId, TenantDb, find, page, start_task

router = APIRouter()


class SendMore(BaseModel):
    key: Key
    smtp_account_id: UUID
    emails: str = Field(max_length=40_000)


class NewMailing(SendMore):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


def _counts(s, ids) -> dict:
    out = {id: {"waiting": 0, "accepted": 0, "failed": 0, "bounced": 0} for id in ids}
    for id, *numbers in s.execute(select(
            Send.mailing_id, func.count().filter(Send.status.in_(["queued", "sending"])),
            func.count().filter(Send.status == "accepted", Send.bounced_at.is_(None)),
            func.count().filter(Send.status.in_(["failed", "unknown"])), func.count().filter(Send.bounced_at.is_not(None)))
            .where(Send.mailing_id.in_(ids)).group_by(Send.mailing_id)):
        out[id] = dict(zip(out[id], numbers))
    return out


@router.get("/mailings")
def mailings(s: TenantDb, p: int = 1):
    rows, more = page(s, select(Mailing).where(Mailing.url == "").order_by(Mailing.created_at.desc()), p)
    counts = _counts(s, [m.id for m, in rows])
    return {"more": more, "rows": [{"id": m.id, "subject": m.subject, "at": m.created_at, "counts": counts[m.id]} for m, in rows]}


def _queue(s, business_id: UUID, data: SendMore, id: UUID, wanted: list[str]) -> dict:
    result = bulk.queue(s, business_id, data.smtp_account_id, wanted, "mailing", Send.mailing_id, id, "email")
    activity.record(s, "customer", "Emails queued", f"{result['queued']} bulk emails", business_id)
    return result


@router.post("/mailings")
def create(data: NewMailing, s: TenantDb, business_id: BusinessId):
    wanted = bulk.addresses(data.emails)

    def make():
        bulk.allowed(s.get_one(Business, business_id), len(wanted))
        m = Mailing(id=uuid4(), business_id=business_id, subject=" ".join(data.subject.split()), body=data.message)
        s.add(m)
        s.flush()
        return {"id": str(m.id)} | _queue(s, business_id, data, m.id, wanted)
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


@router.get("/mailings/{id}")
def get(id: UUID, s: TenantDb):
    m = find(s, Mailing, id)
    sends = s.scalars(select(Send).where(Send.mailing_id == id).order_by(
        (Send.status == "queued"), Send.created_at.desc(), Send.id).limit(500)).all()
    biz = s.get_one(Business, m.business_id)
    return {"id": m.id, "subject": m.subject, "message": m.body, "at": m.created_at, "counts": _counts(s, [id])[id],
            "business": biz.name, "contact": biz.email, "address": biz.address, "sends": [send_row(x, m.subject) for x in sends]}


@router.post("/mailings/{id}/send")
def send_more(id: UUID, data: SendMore, s: TenantDb, business_id: BusinessId):
    """The same email to more people. Who already has it is left out."""
    wanted = bulk.addresses(data.emails)

    def make():
        find(s, Mailing, id)
        bulk.allowed(s.get_one(Business, business_id), len(wanted))
        return _queue(s, business_id, data, id, wanted)
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result
