import csv
import io
import re
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Request, Response, UploadFile
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import func, select

from .. import activity, bulk, events, ledger, sender
from ..db import system_session
from ..errors import Problem
from ..invoicing import Email, once
from ..questions import Answers, Color, Link, Questions, Reminders, read as read_answers
from ..messages import event_file, invitation_url, join_lines
from ..models import Business, Invitation, Rsvp, Send
from ..tasks import send_account
from ..timeutil import moment_of, now
from .appointments import ics
from .business import Key, picture, send_row
from .common import BusinessId, TenantDb, client_ip, find, page, rate_limit, start_task

router = APIRouter()
MAX_GUESTS = 5000


class InvitationIn(BaseModel):
    """What is left out of a change stays as it is."""
    title: str = Field(min_length=1, max_length=120)
    starts_at: datetime  # in the zone of the invitation when it has none
    ends_at: datetime | None = None
    mode: Literal["in_person", "video", "phone", "both"] = "in_person"
    place: str = Field(default="", max_length=300)
    link: Link = ""
    phone: str = Field(default="", max_length=30)
    message: str = Field(default="", max_length=2000)
    reply_by: datetime | None = None
    capacity: int | None = Field(default=None, ge=1, le=100_000)
    waiting_list: bool = False
    questions: Questions = []
    color: Color = ""
    layout: Literal["classic", "side", "bold"] = "classic"
    reminders: Reminders = []
    remind_from: UUID | None = None


# A change of one of these is news for the guests.
NEWS = ("starts_at", "ends_at", "mode", "place", "link", "phone")


def _apply(s, i: Invitation, d: InvitationIn) -> None:
    at = lambda v: v if v is None or v.tzinfo else moment_of(v.date(), v.time(), i.timezone)
    given = {k: getattr(d, k) for k in d.model_fields_set} | {"place": d.place}
    for k in ("starts_at", "ends_at", "reply_by"):
        if k in given:
            given[k] = at(given[k])
    given = {k: v.strip() if isinstance(v, str) else v for k, v in given.items()}
    value = lambda k: given.get(k, getattr(i, k))
    if given["starts_at"] <= now() and given["starts_at"] != i.starts_at:
        raise Problem("Choose a date in the future.", field="starts_at")
    if value("ends_at") and not given["starts_at"] < value("ends_at") <= given["starts_at"] + timedelta(days=31):
        raise Problem("The end must be after the start, within a month.", field="ends_at")
    if value("reply_by") and value("reply_by") > given["starts_at"]:
        raise Problem("The last day to reply must be before the event.", field="reply_by")
    if value("mode") in ("in_person", "both", None) and not given["place"]:
        raise Problem("Place is empty.", field="place")
    if "questions" in given:
        given["questions"] = [q.model_dump() for q in d.questions]
    if value("reminders"):
        sender.usable_account(s, value("remind_from"))
    elif given.get("remind_from"):
        given["remind_from"] = None
    old, moved = i.reminders or [], given["starts_at"] != i.starts_at
    news = i.title is not None and any(k in given and given[k] != getattr(i, k) for k in NEWS)
    for k, v in given.items():
        setattr(i, k, v)
    # A reminder that is already late for the new time, or was only added now, is not sent. One that was sent but is still
    # to come at the new time goes out again.
    late = lambda m: i.starts_at - timedelta(minutes=m) <= now()
    i.reminded = [m for m in i.reminders or [] if late(m) and (moved or m not in old or m in i.reminded)]
    i.remind_problem = ""
    if news:
        i.sequence += 1
        i.changed = bool(events.recipients(s, i))


def _totals(s, ids) -> dict:
    out = {id: {"yes": 0, "maybe": 0, "no": 0, "coming": 0, "waiting": 0} for id in ids}
    for id, answer, waiting, replies, guests in s.execute(select(
            Rsvp.invitation_id, Rsvp.answer, Rsvp.waiting, func.count(), func.sum(Rsvp.guests)).where(
            Rsvp.invitation_id.in_(ids)).group_by(Rsvp.invitation_id, Rsvp.answer, Rsvp.waiting)):
        if waiting:
            out[id]["waiting"] = guests
            continue
        out[id][answer] = replies
        if answer == "yes":
            out[id]["coming"] = guests
    return out


def _row(i: Invitation, totals: dict) -> dict:
    return {"id": i.id, "title": i.title, "starts_at": i.starts_at, "timezone": i.timezone, "place": i.place, "rsvp_open": i.rsvp_open,
            "ends_at": i.ends_at, "mode": i.mode, "capacity": i.capacity, "cancelled": i.cancelled_at is not None,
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
                       timezone=s.get_one(Business, business_id).timezone, reminded=[])
        with s.no_autoflush:
            _apply(s, i, data.invitation)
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
                                            "emails": states, "problems": [send_row(x) for x in problems],
                                            "reach": len(events.recipients(s, i)),
                                            **{k: getattr(i, k) for k in ("link", "phone", "reply_by", "waiting_list", "questions", "color", "layout",
                                                                          "reminders", "remind_from", "remind_problem", "changed")}}


@router.put("/invitations/{id}")
def update(id: UUID, data: InvitationIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    i = find(s, Invitation, id)
    if i.cancelled_at:
        raise Problem("This event was cancelled.", 409)
    with s.no_autoflush:
        _apply(s, i, data)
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


class Tell(BaseModel):
    key: Key
    smtp_account_id: UUID | None = None  # none to only close the note, or to cancel without an email
    message: str = Field(default="", max_length=2000)


def _tell(s, i: Invitation, data: Tell, kind: str) -> int:
    if not data.smtp_account_id:
        return 0
    wanted = events.recipients(s, i)
    bulk.allowed(s.get_one(Business, i.business_id), len(wanted))
    if i.taken_down_at:
        raise Problem("This invitation was taken down and cannot be sent.", 409)
    n = events.queue(s, i, data.smtp_account_id, kind, data.message.strip(), wanted)
    activity.record(s, "customer", "Emails queued", f"{n} about an event", i.business_id)
    return n


@router.post("/invitations/{id}/news")
def tell_guests(id: UUID, data: Tell, s: TenantDb, business_id: BusinessId):
    """Email everyone who may come about a change."""
    def make():
        i = find(s, Invitation, id)
        if i.cancelled_at or i.starts_at <= now():
            raise Problem("This event is over or cancelled.", 409)
        i.changed = False
        return {"queued": _tell(s, i, data, "event_change")}
    result = once(s, business_id, data.key, make)
    s.commit()
    if data.smtp_account_id:
        start_task(send_account, str(data.smtp_account_id))
    return result


@router.post("/invitations/{id}/cancel")
def cancel_event(id: UUID, data: Tell, s: TenantDb, business_id: BusinessId):
    def make():
        i = find(s, Invitation, id)
        if i.cancelled_at or i.starts_at <= now():
            raise Problem("This event is over or cancelled.", 409)
        n = _tell(s, i, data, "event_cancel")
        i.cancelled_at, i.changed = now(), False
        i.sequence += 1
        for x in s.scalars(select(Send).where(Send.invitation_id == id, Send.status == "queued", Send.kind != "event_cancel").with_for_update()):
            sender.finish(s, x, "cancelled", response="The event was cancelled")
        activity.record(s, "customer", "Event cancelled", "", business_id)
        return {"queued": n}
    result = once(s, business_id, data.key, make)
    s.commit()
    if data.smtp_account_id:
        start_task(send_account, str(data.smtp_account_id))
    return result


# --- Guest list, for the host only --------------------------------------------------------

@router.get("/invitations/{id}/guests")
def guests(id: UUID, s: TenantDb, answer: str = "", p: int = 1):
    i = find(s, Invitation, id)
    query = select(Rsvp).where(Rsvp.invitation_id == id).order_by(Rsvp.updated_at.desc(), Rsvp.id)
    if answer in ("yes", "no", "maybe"):
        query = query.where(Rsvp.answer == answer, Rsvp.waiting.is_(False))
    elif answer == "waiting":
        query = query.where(Rsvp.waiting).order_by(None).order_by(Rsvp.updated_at, Rsvp.id)
    rows, more = page(s, query, p)
    return {"title": i.title, "capacity": i.capacity, "totals": _totals(s, [id])[id], "more": more, "rows": [
        {"id": r.id, "name": r.name, "contact": r.contact, "answer": r.answer, "guests": r.guests, "waiting": r.waiting, "answers": r.answers, "at": r.updated_at}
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
    # Questions that are asked now, and those that were asked before and have answers.
    rows = s.scalars(select(Rsvp).where(Rsvp.invitation_id == id).order_by(Rsvp.name)).all()
    asked = {q["id"]: q["label"] for r in rows for q in r.answers} | {q["id"]: q["label"] for q in i.questions}
    w.writerow(["Name", "Phone or email", "Answer", "Guests", "Replied at", *map(_cell, asked.values())])
    for r in rows:
        given = {a["id"]: a["answer"] for a in r.answers}
        w.writerow([_cell(r.name), _cell(r.contact), "waiting list" if r.waiting else r.answer, r.guests,
                    r.updated_at.astimezone(ZoneInfo(i.timezone)).strftime("%d/%m/%Y %H:%M"), *(_cell(given.get(q, "")) for q in asked)])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="guests.csv"'})


@router.post("/invitations/{id}/guests/{guest_id}/place")
def give_place(id: UUID, guest_id: UUID, s: TenantDb, business_id: BusinessId):
    """Take somebody off the waiting list, also over the limit: the host decides."""
    ledger.lock_business(s, business_id)
    i, r = find(s, Invitation, id), find(s, Rsvp, guest_id, invitation_id=id)
    if not r.waiting:
        raise Problem("This guest is not on the waiting list.", 409)
    r.waiting = False
    account_id = events.last_account(s, i)
    try:
        with s.begin_nested():
            emailed = "@" in r.contact and bool(events.queue(s, i, account_id, "event_place", "", [r.contact]))
    except Problem:
        emailed = False
    s.commit()
    if emailed:
        start_task(send_account, str(account_id))
    return {"emailed": emailed}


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
    wanted = bulk.addresses(data.emails)

    def make():
        i = find(s, Invitation, id)
        bulk.allowed(s.get_one(Business, business_id), len(wanted))
        if i.taken_down_at:
            raise Problem("This invitation was taken down and cannot be sent.", 409)
        if i.starts_at <= now() or i.cancelled_at:
            raise Problem("This event was cancelled." if i.cancelled_at else "This event has already started.", 409)
        result = bulk.queue(s, business_id, data.smtp_account_id, wanted, "invitation", Send.invitation_id, id, "invitation")
        activity.record(s, "customer", "Emails queued", f"{result['queued']} invitations", business_id)
        return result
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
        left = events.places_left(s, i)
        return {"title": i.title, "starts_at": i.starts_at, "timezone": i.timezone, "place": i.place, "message": i.message,
                "ends_at": i.ends_at, "mode": i.mode, "reply_by": i.reply_by, "questions": i.questions, "color": i.color, "layout": i.layout,
                "has_image": _has_image(s, i.id), "host": biz.name, "past": i.starts_at <= now(), "cancelled": i.cancelled_at is not None,
                "full": left is not None and left <= 0, "waiting_list": i.waiting_list, "open": _can_reply(i, biz)}


def _can_reply(i: Invitation, biz: Business) -> bool:
    return (i.rsvp_open and not i.cancelled_at and i.starts_at > now() and not (i.reply_by and i.reply_by <= now())
            and biz.status == "active")


@router.get("/public/invitations/{token}/event.ics")
def event_download(token: str, request: Request):
    rate_limit("invitation", client_ip(request), 120, 60)
    with system_session() as s:
        i = _shown(s, token)
        if i.cancelled_at:
            raise Problem("This event was cancelled.", 409)
        biz = s.get_one(Business, i.business_id)
        return ics(event_file(i, biz.name, biz.email))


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
    answers: Answers = {}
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
        if not _can_reply(i, s.get_one(Business, i.business_id)):
            raise Problem("Replies are closed for this invitation.", 409)
        old = s.scalar(select(Rsvp).where(Rsvp.invitation_id == i.id, Rsvp.contact == data.contact))
        if not old and s.scalar(select(func.count()).select_from(Rsvp).where(Rsvp.invitation_id == i.id)) >= MAX_GUESTS:
            raise Problem("This guest list is full. Contact the host.", 409)
        answers = read_answers(i.questions, data.answers) if data.answer != "no" else []
        waiting = False
        if data.answer == "yes" and (left := events.places_left(s, i, old)) is not None and data.guests > left:
            # Somebody with a place who asks for more people keeps the place that they have.
            if not i.waiting_list or old and old.answer == "yes" and not old.waiting:
                raise Problem("This event is full." if left <= 0 else f"There {'is 1 place' if left == 1 else f'are {left} places'} left.", 409, field="guests")
            waiting = True
        r = old or Rsvp(business_id=i.business_id, invitation_id=i.id, contact=data.contact)
        r.name, r.answer, r.updated_at = data.name, data.answer, now()
        r.guests, r.waiting, r.answers = 0 if data.answer == "no" else data.guests, waiting, answers
        s.add(r)
        join = join_lines(i) if data.answer != "no" and not waiting else []
        s.commit()
    return {"ok": True, "waiting": waiting, "join": join}
