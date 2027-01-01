from datetime import date, datetime, timedelta
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select

from .. import activity, captcha, ledger, scheduling, sender
from ..config import limits, settings
from ..db import system_session
from ..errors import Problem
from ..invoicing import once
from ..messages import appointment_url
from ..models import Appointment, BlockedDate, Business, Calendar, ProposalVersion, Send, Service, SmtpAccount
from ..scheduling import CalendarIn, Client
from ..services import live
from ..tasks import send_account
from ..timeutil import moment_of, now, today
from .business import CsvIn, Key, _proposal_of, csv_file, like, send_row
from .common import BusinessId, TenantDb, client_ip, find, page, rate_limit, start_task

router = APIRouter()


def _start_sending(s, appointment_id) -> None:
    """After the commit: send what is ready now. Reminders wait for their own time."""
    for account_id in s.scalars(select(Send.smtp_account_id).where(
            Send.appointment_id == appointment_id, Send.status == "queued", Send.not_before.is_(None)).distinct()):
        start_task(send_account, str(account_id))


def _local(c: Calendar, value: datetime) -> datetime:
    """A time without a zone was typed on the business's own calendar."""
    return value if value.tzinfo else moment_of(value.date(), value.time(), c.timezone)


# --- Booking settings ---------------------------------------------------------------------

@router.get("/calendar")
def calendar(s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    c = scheduling.get_calendar(s, business_id)
    s.commit()
    return {
        "enabled": c.enabled, "timezone": c.timezone, "smtp_account_id": c.smtp_account_id, "hours": c.hours,
        "url": f"{settings().public_url}/b/{c.public_token}", "taken_down": c.taken_down_at is not None,
        "captcha_ready": live().captcha_ready and "booking" not in s.get_one(Business, business_id).features_off,
        "services": [{"id": x.id, "name": x.name, "minutes": x.minutes, "active": x.active}
                     for x in s.scalars(select(Service).order_by(Service.active.desc(), Service.created_at))],
        "blocked": [{"day": b.day, "note": b.note} for b in s.scalars(
            select(BlockedDate).where(BlockedDate.day >= now().date() - timedelta(days=1)).order_by(BlockedDate.day))]}


@router.put("/calendar")
def save_calendar(data: CalendarIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    scheduling.save_calendar(s, scheduling.get_calendar(s, business_id), data)
    activity.record(s, "customer", "Booking settings changed", "open" if data.enabled else "closed", business_id)
    s.commit()
    return {"ok": True}


class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    minutes: int = Field(ge=5, le=720)
    active: bool = True


def _name_free(s, name: str, skip: UUID | None = None) -> str:
    name = " ".join(name.split())
    same = s.scalar(select(Service.id).where(func.lower(Service.name) == name.lower(), Service.active))
    if same and same != skip:
        raise Problem("You already have a service with this name.", field="name")
    return name


@router.post("/services")
def add_service(data: ServiceIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    if s.scalar(select(func.count()).select_from(Service).where(Service.active)) >= 50:
        raise Problem("You can have up to 50 services.")
    x = Service(business_id=business_id, name=_name_free(s, data.name), minutes=data.minutes)
    s.add(x)
    s.commit()
    return {"id": x.id}


@router.put("/services/{id}")
def change_service(id: UUID, data: ServiceIn, s: TenantDb, business_id: BusinessId):
    """Appointments that are already booked keep their name and length."""
    ledger.lock_business(s, business_id)
    x = find(s, Service, id)
    x.name, x.minutes, x.active = _name_free(s, data.name, id) if data.active else x.name, data.minutes, data.active
    s.commit()
    return {"ok": True}


class Block(BaseModel):
    first: date
    last: date | None = None
    note: str = Field(default="", max_length=100)


@router.post("/blocked-dates")
def block(data: Block, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    c = scheduling.get_calendar(s, business_id)
    last = data.last or data.first
    if last < data.first or (last - data.first).days > 366:
        raise Problem("The last day must be after the first day, within one year.", field="last")
    for n in range((last - data.first).days + 1):
        s.merge(BlockedDate(business_id=business_id, day=data.first + timedelta(days=n), note=data.note.strip()))
    zone = ZoneInfo(c.timezone)
    booked = s.scalar(select(func.count()).select_from(Appointment).where(
        Appointment.status != "cancelled", Appointment.starts_at > now(),
        Appointment.starts_at >= datetime.combine(data.first, datetime.min.time(), zone),
        Appointment.starts_at < datetime.combine(last + timedelta(days=1), datetime.min.time(), zone)))
    s.commit()
    return {"already_booked": booked}


@router.delete("/blocked-dates/{day}")
def unblock(day: date, s: TenantDb, business_id: BusinessId):
    row = s.get(BlockedDate, (business_id, day))
    if row:
        s.delete(row)
        s.commit()
    return {"ok": True}


# --- Appointments -------------------------------------------------------------------------

def row(a: Appointment) -> dict:
    return {"id": a.id, "service": a.service_name, "starts_at": a.starts_at, "ends_at": a.ends_at, "status": a.status,
            "client_name": a.client_name, "client_email": a.client_email, "client_phone": a.client_phone,
            "source": a.source, "requested_start": a.requested_start, "email_problem": a.email_problem,
            "past": a.starts_at <= now(), "taken_down": a.taken_down_at is not None}


@router.get("/appointments")
def appointments(s: TenantDb, business_id: BusinessId, view: str = "", q: str = "", p: int = 1):
    query = select(Appointment)
    if view == "past":
        query = query.where(Appointment.starts_at <= now()).order_by(Appointment.starts_at.desc())
    elif view == "cancelled":
        query = query.where(Appointment.status == "cancelled").order_by(Appointment.starts_at.desc())
    else:
        query = query.where(Appointment.starts_at > now(), Appointment.status != "cancelled").order_by(Appointment.starts_at)
        if view == "requests":
            query = query.where(Appointment.requested_start.is_not(None))
    if q.strip():
        query = query.where(or_(Appointment.client_name.ilike(like(q)), Appointment.client_email.ilike(like(q)),
                                Appointment.client_phone.ilike(like(q))))
    rows, more = page(s, query, p)
    return {"rows": [row(a) for a, in rows], "more": more, "timezone": s.get_one(Business, business_id).timezone,
            "has_services": bool(s.scalar(select(Service.id).where(Service.active).limit(1)))}


@router.get("/appointments/times")
def times(service_id: UUID, day: date, s: TenantDb, business_id: BusinessId):
    """Free times on one day, as a help. The business may also book any other free time."""
    c = s.get(Calendar, business_id)
    if not c:
        return {"times": []}
    free = scheduling.free_times(s, c, find(s, Service, service_id).minutes, day, 1)
    return {"times": free.get(day.isoformat(), [])}


class BookIn(Client):
    key: Key
    service_id: UUID
    start: datetime
    smtp_account_id: UUID
    note: str = Field(default="", max_length=1000)


@router.post("/appointments")
def create(data: BookIn, s: TenantDb, business_id: BusinessId):
    def make():
        biz, c = s.get_one(Business, business_id), scheduling.get_calendar(s, business_id)
        service = find(s, Service, data.service_id, active=True)
        a = scheduling.book(s, biz, c, service, _local(c, data.start), data, "form", data.smtp_account_id, data.note)
        return {"id": str(a.id)}
    result = once(s, business_id, data.key, make)
    s.commit()
    _start_sending(s, result["id"])
    return result


@router.get("/appointments/{id}")
def get(id: UUID, s: TenantDb, business_id: BusinessId):
    a = find(s, Appointment, id)
    sends = s.scalars(select(Send).where(Send.appointment_id == id).order_by(Send.created_at.desc(), Send.id)).all()
    return row(a) | {"note": a.note, "url": appointment_url(a), "timezone": s.get_one(Business, business_id).timezone,
                     "minutes": int((a.ends_at - a.starts_at).total_seconds() // 60), "service_id": a.service_id, "proposal": _proposal_of(s, a.proposal_id),
                     "sends": [send_row(x) for x in sends]}


def _locked(s, business_id: UUID, id: UUID) -> tuple[Appointment, Calendar]:
    ledger.lock_business(s, business_id)
    return find(s, Appointment, id), s.get_one(Calendar, business_id)


@router.post("/appointments/{id}/cancel")
def cancel(id: UUID, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.cancel(s, a, c, by_client=False)
    s.commit()
    _start_sending(s, id)
    return {"ok": True}


@router.post("/appointments/{id}/confirmation")
def confirm_again(id: UUID, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.confirm_again(s, a, c)
    s.commit()
    _start_sending(s, id)
    return {"ok": True}


class Move(BaseModel):
    start: datetime


@router.post("/appointments/{id}/move")
def move(id: UUID, data: Move, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.move(s, a, c, _local(c, data.start))
    s.commit()
    _start_sending(s, id)
    return {"ok": True}


class Decide(BaseModel):
    accept: bool


@router.post("/appointments/{id}/request")
def decide(id: UUID, data: Decide, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.decide(s, a, c, data.accept)
    s.commit()
    _start_sending(s, id)
    return {"ok": True}


# --- CSV ----------------------------------------------------------------------------------

@router.post("/appointments/csv/read")
def csv_read(_: BusinessId, file: Annotated[UploadFile, File()]):
    return csv_file(file, scheduling.FIELDS)


def _checked(s, business_id: UUID, data: CsvIn):
    ledger.lock_business(s, business_id)
    c = scheduling.get_calendar(s, business_id)
    return c, scheduling.preview(s, c, data.content, data.mapping)


@router.post("/appointments/csv/preview")
def csv_preview(data: CsvIn, s: TenantDb, business_id: BusinessId):
    c, rows = _checked(s, business_id, data)
    return {"timezone": c.timezone, "rows": [{
        "row": r["row"], "errors": r["errors"], "warnings": r["warnings"], "start": r["start"],
        **{k: r["values"][k] for k in ("client_name", "client_email", "service")}} for r in rows]}


class CsvBook(CsvIn):
    key: Key
    smtp_account_id: UUID


@router.post("/appointments/csv/create")
def csv_create(data: CsvBook, s: TenantDb, business_id: BusinessId):
    """Books every row without errors, or none of them."""
    def make():
        c, rows = _checked(s, business_id, data)
        good = [r for r in rows if not r["errors"]]
        if not good:
            raise Problem("No row can be used.")
        biz, account = s.get_one(Business, business_id), sender.usable_account(s, data.smtp_account_id)
        for r in good:
            try:
                scheduling.book(s, biz, c, r["service"], r["start"], Client(**{k: r["values"][k] for k in Client.model_fields}),
                                "csv", account.id)
            except Problem as e:
                raise Problem(f"Row {r['row']}: {e.message} Nothing was booked.", e.status)
        activity.record(s, "customer", "Appointments uploaded", str(len(good)), business_id)
        return {"booked": len(good)}
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


# --- Public pages -------------------------------------------------------------------------

def _open_calendar(s, token: str) -> tuple[Calendar, Business]:
    c = s.scalar(select(Calendar).where(Calendar.public_token == token))
    if not c or c.taken_down_at:
        raise Problem("This booking page is not available.", 404)
    return c, s.get_one(Business, c.business_id)


def _is_open(c: Calendar, biz: Business) -> bool:
    return c.enabled and biz.status == "active" and not {"appointments", "booking"} & set(biz.features_off) and live().captcha_ready


def _business(biz: Business) -> dict:
    return {"name": biz.name, "address": biz.address, "phone": biz.phone, "email": biz.email}


def booking_url(s, biz: Business) -> str | None:
    """The booking page, if a client can really book there now."""
    c = s.get(Calendar, biz.id)
    if not c or c.taken_down_at or not _is_open(c, biz):
        return None
    service = s.scalar(select(Service.id).where(Service.business_id == biz.id, Service.active).limit(1))
    return f"{settings().public_url}/b/{c.public_token}" if service else None


def _shown_proposal(s, token: str, business_id: UUID) -> ProposalVersion | None:
    """The proposal that a visitor came from, only if it belongs to this business and its page is open."""
    v = s.scalar(select(ProposalVersion).where(ProposalVersion.public_token == token, ProposalVersion.business_id == business_id)) if token else None
    return v if v and v.status != "draft" and not v.taken_down_at else None


@router.get("/public/booking/{token}")
def booking_page(token: str, request: Request, proposal: str = ""):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        c, biz = _open_calendar(s, token)
        services = s.scalars(select(Service).where(Service.business_id == biz.id, Service.active).order_by(Service.created_at))
        about = _shown_proposal(s, proposal, biz.id)
        return {"business": _business(biz), "timezone": c.timezone, "open": _is_open(c, biz),
                "proposal": {"title": about.title, "client_name": about.client_name} if about else None,
                "captcha_key": live().turnstile_site_key, "days_ahead": limits()["booking_days_ahead"],
                "services": [{"id": x.id, "name": x.name, "minutes": x.minutes} for x in services]}


def _week(s, c: Calendar, minutes: int, first: date | None, skip: UUID | None = None) -> dict:
    """The first seven days from `first` that can still be booked."""
    earliest = today(c.timezone)
    return {"days": scheduling.free_times(s, c, minutes, max(first or earliest, earliest), 7, skip)}


@router.get("/public/booking/{token}/times")
def booking_times(token: str, service_id: UUID, request: Request, first: date | None = None):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        c, biz = _open_calendar(s, token)
        if not _is_open(c, biz):
            return {"days": {}}
        return _week(s, c, find(s, Service, service_id, business_id=biz.id, active=True).minutes, first)


class PublicBooking(Client):
    key: Key
    service_id: UUID
    start: datetime
    captcha: str = Field(default="", max_length=4000)
    proposal: str = Field(default="", max_length=100)  # the private link that the visitor came from
    company: str = Field(default="", max_length=200)  # hidden field that only bots fill in


@router.post("/public/booking/{token}")
def book(token: str, data: PublicBooking, request: Request):
    ip = client_ip(request)
    rate_limit("book-ip", ip, 10, 3600)
    if data.company or data.start.tzinfo is None:
        raise Problem("This booking could not be made.")
    captcha.check(live(), data.captcha, ip)
    with system_session() as s:
        c, biz = _open_calendar(s, token)
        rate_limit("book-email", data.client_email, 5, 86400)
        rate_limit("book-business", str(biz.id), 200, 3600)

        def make():
            s.refresh(biz)
            if not _is_open(c, biz):
                raise Problem("This business is not taking online bookings now.", 409)
            service = find(s, Service, data.service_id, business_id=biz.id, active=True)
            if s.scalar(select(func.count()).select_from(Appointment).where(
                    Appointment.business_id == biz.id, Appointment.client_email == data.client_email,
                    Appointment.status != "cancelled", Appointment.starts_at > now())) >= limits()["booking_open_per_email"]:
                raise Problem("There are already several bookings with this email address. Contact the business to add more.", 409)
            if not scheduling.is_free(s, c, service.minutes, data.start):
                raise Problem(scheduling.CLASH, 409)
            a = scheduling.book(s, biz, c, service, data.start, data, "link", c.smtp_account_id, soft=True)
            about = _shown_proposal(s, data.proposal, biz.id)
            a.proposal_id = about.proposal_id if about else None
            activity.record(s, "visitor", "Appointment booked", "", biz.id)
            confirmation = s.scalar(select(Send).where(Send.appointment_id == a.id, Send.kind == "booking"))
            held = sender.waiting_for(s, confirmation) if confirmation else None
            return {"token": a.public_token, "emailed": not a.email_problem, "late": held is not None, "id": str(a.id)}
        result = once(s, biz.id, f"public:{data.key}"[:80], make)
        s.commit()
        _start_sending(s, UUID(result["id"]))
    return {"token": result["token"], "emailed": result["emailed"], "late": result.get("late", False)}


def _public(s, token: str) -> tuple[Appointment, Calendar, Business]:
    a = s.scalar(select(Appointment).where(Appointment.public_token == token))
    if not a or a.taken_down_at:
        raise Problem("This appointment is not available.", 404)
    return a, s.get_one(Calendar, a.business_id), s.get_one(Business, a.business_id)


@router.get("/public/appointments/{token}")
def appointment_page(token: str, request: Request):
    """Opening the page changes nothing, because mail apps open links by themselves."""
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        a, c, biz = _public(s, token)
        return {"business": _business(biz), "timezone": c.timezone, "service": a.service_name, "starts_at": a.starts_at,
                "ends_at": a.ends_at, "status": a.status, "requested_start": a.requested_start, "past": a.starts_at <= now()}


@router.get("/public/appointments/{token}/times")
def new_times(token: str, request: Request, first: date | None = None):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        a, c, _ = _public(s, token)
        return _week(s, c, int((a.ends_at - a.starts_at).total_seconds() // 60), first, a.id)


class Reply(BaseModel):
    action: Annotated[str, Field(pattern="^(confirm|cancel|new_time)$")]
    start: datetime | None = None


@router.post("/public/appointments/{token}")
def reply(token: str, data: Reply, request: Request):
    rate_limit("appointment-reply", client_ip(request), 30, 3600)
    rate_limit("appointment-one", token, 20, 86400)
    with system_session() as s:
        a, c, biz = _public(s, token)
        ledger.lock_business(s, biz.id)
        s.refresh(a)
        if biz.status != "active":
            raise Problem("Contact the business to change this appointment.", 403)
        if a.starts_at <= now():
            raise Problem("This appointment has already started.", 409)
        if a.status == "cancelled" and data.action != "cancel":
            raise Problem("This appointment was cancelled.", 409)
        if data.action == "confirm":
            a.status = "confirmed"
        elif data.action == "cancel":
            scheduling.cancel(s, a, c, by_client=True)
        else:
            minutes = int((a.ends_at - a.starts_at).total_seconds() // 60)
            if not data.start or not data.start.tzinfo or not scheduling.is_free(s, c, minutes, data.start, a.id):
                raise Problem(scheduling.CLASH, 409)
            a.requested_start = data.start
        s.commit()
    return {"ok": True}
