import csv
import io
import re
import secrets
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Request, Response, UploadFile
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import func, select

from .. import activity, ledger, sender
from ..config import limits
from ..db import system_session
from ..errors import Problem
from ..invoicing import Email, once
from ..messages import invitation_url
from ..models import Business, Invitation, Rsvp, Send
from ..tasks import send_account
from ..timeutil import moment_of, now
from .business import Key, picture, send_row
from .common import BusinessId, TenantDb, client_ip, find, page, rate_limit, start_task

router = APIRouter()
MAX_GUESTS = 5000


class InvitationIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    starts_at: datetime  # in the zone of the invitation when it has none
    place: str = Field(min_length=1, max_length=300)
    message: str = Field(default="", max_length=2000)


def _apply(i: Invitation, d: InvitationIn) -> None:
    starts = d.starts_at if d.starts_at.tzinfo else moment_of(d.starts_at.date(), d.starts_at.time(), i.timezone)
    if starts <= now() and starts != i.starts_at:
        raise Problem("Choose a date in the future.", field="starts_at")
    i.title, i.starts_at, i.place, i.message = d.title.strip(), starts, d.place.strip(), d.message.strip()


def _totals(s, ids) -> dict:
    out = {id: {"yes": 0, "maybe": 0, "no": 0, "coming": 0} for id in ids}
    for id, answer, replies, guests in s.execute(select(
            Rsvp.invitation_id, Rsvp.answer, func.count(), func.sum(Rsvp.guests)).where(
            Rsvp.invitation_id.in_(ids)).group_by(Rsvp.invitation_id, Rsvp.answer)):
        out[id][answer] = replies
        if answer == "yes":
            out[id]["coming"] = guests
    return out


def _row(i: Invitation, totals: dict) -> dict:
    return {"id": i.id, "title": i.title, "starts_at": i.starts_at, "timezone": i.timezone, "place": i.place, "rsvp_open": i.rsvp_open,
            "past": i.starts_at <= now(), "taken_down": i.taken_down_at is not None, "totals": totals}


@router.get("/invitations")
def invitations(s: TenantDb, p: int = 1):
    rows, more = page(s, select(Invitation).order_by(Invitation.starts_at.desc()), p)
    totals = _totals(s, [i.id for i, in rows])
    return {"rows": [_row(i, totals[i.id]) for i, in rows], "more": more}


class CreateInvitation(BaseModel):
    key: Key
    invitation: InvitationIn


@router.post("/invitations")
def create(data: CreateInvitation, s: TenantDb, business_id: BusinessId):
    def make():
        i = Invitation(id=uuid4(), business_id=business_id, public_token=secrets.token_urlsafe(24),
                       timezone=s.get_one(Business, business_id).timezone)
        _apply(i, data.invitation)
        s.add(i)
        s.flush()
        return {"id": str(i.id)}
    result = once(s, business_id, data.key, make)
    s.commit()
    return result


def _has_image(s, id: UUID) -> bool:
    return bool(s.scalar(select(Invitation.image.is_not(None)).where(Invitation.id == id)))


@router.get("/invitations/{id}")
def get(id: UUID, s: TenantDb):
    i = find(s, Invitation, id)
    states = dict(s.execute(select(Send.status, func.count()).where(Send.invitation_id == id).group_by(Send.status)).all())
    problems = s.scalars(select(Send).where(Send.invitation_id == id, (Send.status.in_(["failed", "unknown"]))
                                            | Send.bounced_at.is_not(None)).order_by(Send.created_at.desc()).limit(50))
    return _row(i, _totals(s, [id])[id]) | {"message": i.message, "has_image": _has_image(s, id), "url": invitation_url(i),
                                            "emails": states, "problems": [send_row(x) for x in problems]}


@router.put("/invitations/{id}")
def update(id: UUID, data: InvitationIn, s: TenantDb):
    _apply(find(s, Invitation, id), data)
    s.commit()
    return {"ok": True}


@router.delete("/invitations/{id}")
def delete_invitation(id: UUID, s: TenantDb, business_id: BusinessId):
    """Only one that nobody was emailed: the sent emails and their count keep pointing to the others."""
    ledger.lock_business(s, business_id)
    i = find(s, Invitation, id)
    if s.scalar(select(Send.id).where(Send.invitation_id == id).limit(1)):
        raise Problem("This invitation was emailed, so it cannot be deleted. You can close its replies.", 409)
    s.delete(i)
    s.commit()
    return {"ok": True}


@router.post("/invitations/{id}/image")
def upload_image(id: UUID, s: TenantDb, file: Annotated[UploadFile, File()]):
    find(s, Invitation, id).image = picture(file, (1600, 1600), "JPEG")
    s.commit()
    return {"ok": True}


@router.delete("/invitations/{id}/image")
def delete_image(id: UUID, s: TenantDb):
    find(s, Invitation, id).image = None
    s.commit()
    return {"ok": True}


@router.get("/invitations/{id}/image")
def image(id: UUID, s: TenantDb):
    data = find(s, Invitation, id).image
    if not data:
        raise Problem("No picture.", 404)
    return Response(data, media_type="image/jpeg")


class Open(BaseModel):
    open: bool


@router.post("/invitations/{id}/rsvp")
def set_open(id: UUID, data: Open, s: TenantDb):
    find(s, Invitation, id).rsvp_open = data.open
    s.commit()
    return {"ok": True}


# --- Guest list, for the host only --------------------------------------------------------

@router.get("/invitations/{id}/guests")
def guests(id: UUID, s: TenantDb, answer: str = "", p: int = 1):
    i = find(s, Invitation, id)
    query = select(Rsvp).where(Rsvp.invitation_id == id).order_by(Rsvp.updated_at.desc(), Rsvp.id)
    if answer in ("yes", "no", "maybe"):
        query = query.where(Rsvp.answer == answer)
    rows, more = page(s, query, p)
    return {"title": i.title, "totals": _totals(s, [id])[id], "more": more, "rows": [
        {"id": r.id, "name": r.name, "contact": r.contact, "answer": r.answer, "guests": r.guests, "at": r.updated_at}
        for r, in rows]}


def _cell(value) -> str:
    """Guests type these values, and a spreadsheet would run one that looks like a formula."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/invitations/{id}/guests.csv")
def guests_csv(id: UUID, s: TenantDb):
    i = find(s, Invitation, id)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Name", "Phone or email", "Answer", "Guests", "Replied at"])
    for r in s.scalars(select(Rsvp).where(Rsvp.invitation_id == id).order_by(Rsvp.name)):
        w.writerow([_cell(r.name), _cell(r.contact), r.answer, r.guests, r.updated_at.astimezone(ZoneInfo(i.timezone)).strftime("%d/%m/%Y %H:%M")])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="guests.csv"'})


@router.delete("/invitations/{id}/guests/{guest_id}")
def remove_guest(id: UUID, guest_id: UUID, s: TenantDb):
    s.delete(find(s, Rsvp, guest_id, invitation_id=id))
    s.commit()
    return {"ok": True}


# --- Email the invitation -----------------------------------------------------------------

class SendInvitation(BaseModel):
    key: Key
    smtp_account_id: UUID
    emails: str = Field(min_length=3, max_length=40_000)  # pasted, one per line or with commas


@router.post("/invitations/{id}/send")
def send(id: UUID, data: SendInvitation, s: TenantDb, business_id: BusinessId):
    """Each address gets this invitation once. Addresses that already have it are left out."""
    check, wanted, wrong = TypeAdapter(Email), [], []
    for part in filter(None, re.split(r"[\s,;]+", data.emails)):
        try:
            wanted.append(check.validate_python(part.strip("<>")))
        except ValidationError:
            wrong.append(part[:80])
    if wrong:
        raise Problem("These are not email addresses: " + ", ".join(wrong[:5]) + (" and more" if len(wrong) > 5 else ""),
                      field="emails")
    wanted = list(dict.fromkeys(wanted))
    if len(wanted) > limits()["invitation_max_emails"]:
        raise Problem(f"Send to at most {limits()['invitation_max_emails']} people at a time.", field="emails")

    def make():
        i = find(s, Invitation, id)
        if s.get_one(Business, business_id).status != "active":
            raise Problem("Your account is suspended. Contact us.", 403)
        if i.taken_down_at:
            raise Problem("This invitation was taken down and cannot be sent.", 409)
        if i.starts_at <= now():
            raise Problem("This event has already started.", 409)
        have = set(s.scalars(select(Send.to_email).where(
            Send.invitation_id == id, Send.to_email.in_(wanted), Send.status.not_in(["failed", "cancelled"]))))
        blocked = sender.blocked_emails(s, business_id, wanted)
        emails = [e for e in wanted if e not in have and e not in blocked]
        if not emails:
            raise Problem("Everyone on this list already has the invitation, opted out or bounced before.", 409)
        sender.queue(s, sender.usable_account(s, data.smtp_account_id),
                     [{"kind": "invitation", "invitation_id": id, "to_email": e} for e in emails])
        activity.record(s, "customer", "Emails queued", f"{len(emails)} invitations", business_id)
        return {"queued": len(emails), "already": len(have), "blocked": len(blocked.keys() - have)}
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


# --- Public page --------------------------------------------------------------------------

def _shown(s, token: str) -> Invitation:
    i = s.scalar(select(Invitation).where(Invitation.public_token == token))
    if not i or i.taken_down_at:
        raise Problem("This invitation is not available.", 404)
    return i


@router.get("/public/invitations/{token}")
def invitation_page(token: str, request: Request):
    rate_limit("invitation", client_ip(request), 120, 60)
    with system_session() as s:
        i = _shown(s, token)
        biz = s.get_one(Business, i.business_id)
        return {"title": i.title, "starts_at": i.starts_at, "timezone": i.timezone, "place": i.place, "message": i.message,
                "has_image": _has_image(s, i.id), "host": biz.name, "past": i.starts_at <= now(),
                "open": i.rsvp_open and i.starts_at > now() and biz.status == "active"}


@router.get("/public/invitations/{token}/image")
def public_image(token: str, request: Request):
    rate_limit("invitation", client_ip(request), 120, 60)
    with system_session() as s:
        data = _shown(s, token).image
        if not data:
            raise Problem("No picture.", 404)
        return Response(data, media_type="image/jpeg")


class RsvpIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    contact: str = Field(min_length=3, max_length=254)
    answer: Literal["yes", "no", "maybe"]
    guests: int = Field(default=1, ge=1, le=50)  # the person who replies is counted too
    company: str = Field(default="", max_length=200)  # hidden field that only bots fill in

    @model_validator(mode="after")
    def tidy(self):
        self.name, contact = " ".join(self.name.split()), self.contact.strip()
        if "@" in contact:
            try:
                self.contact = TypeAdapter(Email).validate_python(contact)
            except ValidationError:
                raise ValueError("Enter a full email address or phone number")
        else:
            digits = re.sub(r"[\s().-]", "", contact)
            if not re.fullmatch(r"\+?\d{8,15}", digits):
                raise ValueError("Enter a full email address or phone number")
            # The same Indian mobile can be typed with +91, 91, 0 or nothing in front.
            local = re.fullmatch(r"(?:\+?91|0)?([6-9]\d{9})", digits)
            self.contact = f"+91{local[1]}" if local else digits
        return self


@router.post("/public/invitations/{token}/rsvp")
def rsvp(token: str, data: RsvpIn, request: Request):
    """A second reply from the same phone or email replaces the first."""
    rate_limit("rsvp", client_ip(request), 20, 3600)
    if data.company:
        return {"ok": True}
    with system_session() as s:
        i = _shown(s, token)
        ledger.lock_business(s, i.business_id)
        s.refresh(i)
        if not i.rsvp_open or i.starts_at <= now() or s.get_one(Business, i.business_id).status != "active":
            raise Problem("Replies are closed for this invitation.", 409)
        old = s.scalar(select(Rsvp).where(Rsvp.invitation_id == i.id, Rsvp.contact == data.contact))
        if not old and s.scalar(select(func.count()).select_from(Rsvp).where(Rsvp.invitation_id == i.id)) >= MAX_GUESTS:
            raise Problem("This guest list is full. Contact the host.", 409)
        r = old or Rsvp(business_id=i.business_id, invitation_id=i.id, contact=data.contact)
        r.name, r.answer, r.updated_at = data.name, data.answer, now()
        r.guests = 0 if data.answer == "no" else data.guests
        s.add(r)
        s.commit()
    return {"ok": True}
