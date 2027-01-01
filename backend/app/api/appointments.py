from datetime import date, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from .. import activity, bulk, captcha, ledger, outside, questions, scheduling, sender
from ..config import limits, settings
from ..db import system_session
from ..errors import Problem
from ..invoicing import once
from ..messages import appointment_url, calendar_file, way_lines
from ..models import Appointment, BlockedDate, Business, Calendar, Connection, Mailing, ProposalVersion, Send, Service
from ..render import qr_data_uri, upi_link
from ..scheduling import CalendarIn, Client, DayHours, Guest, Kind, PageIn, ServiceIn, Way
from ..services import live
from ..tasks import send_account, sync_appointment, system_email
from ..timeutil import moment_of, now, read_zone, today, zones
from .business import CsvIn, Key, _proposal_of, csv_file, like, picture, send_row
from .common import BusinessId, TenantDb, client_ip, find, page, rate_limit, start_task

router = APIRouter()


def _start(s, appointment_id) -> None:
    """After the commit: send what is ready now, and bring connected accounts in line. Reminders wait for their own time."""
    if s.scalar(select(Appointment.sync_at).where(Appointment.id == appointment_id)):
        start_task(sync_appointment, str(appointment_id))
    for account_id in s.scalars(select(Send.smtp_account_id).where(
            Send.appointment_id == appointment_id, Send.status == "queued", Send.not_before.is_(None)).distinct()):
        start_task(send_account, str(account_id))


def start_sending(appointment_id: UUID) -> None:
    with system_session() as s:
        _start(s, appointment_id)


def _local(c: Calendar, value: datetime) -> datetime:
    """A time without a zone was typed on the business's own calendar."""
    return value if value.tzinfo else moment_of(value.date(), value.time(), c.timezone)


# --- Booking settings ---------------------------------------------------------------------

def service_row(c: Calendar, x: Service) -> dict:
    return {k: getattr(x, k) for k in ("id", *ServiceIn.model_fields)} | {"url": scheduling.page_url(c, x)}


@router.get("/calendar")
def calendar(s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    c, biz = scheduling.get_calendar(s, business_id), s.get_one(Business, business_id)
    s.commit()
    return {
        "enabled": c.enabled, "timezone": c.timezone, "smtp_account_id": c.smtp_account_id, "hours": c.hours,
        "url": scheduling.page_url(c), "taken_down": c.taken_down_at is not None,
        "captcha_ready": live().captcha_ready and "booking" not in biz.features_off,
        "page": {"title": c.title, "intro": c.intro, "color": c.color, "slug": c.slug, "notify": c.notify,
                 "has_photo": _has_photo(s, c), "has_logo": _has_logo(s, biz)},
        "currency": biz.currency, "business": {"name": biz.name, "address": biz.address, "phone": biz.phone, "email": biz.email},
        "makers": list(s.scalars(select(Connection.provider).where(Connection.problem == ""))), "can_connect": any(all(outside.keys(live(), p)) for p in outside.PROVIDERS),
        "can_pay": bool(biz.payment_link or biz.upi_id and biz.currency == "INR"),
        "usual": {"notice_minutes": limits()["booking_notice_minutes"], "days_ahead": limits()["booking_days_ahead"]},
        "services": [service_row(c, x) for x in s.scalars(select(Service).order_by(Service.active.desc(), Service.created_at))],
        "blocked": [{"day": b.day, "note": b.note, "hours": b.hours} for b in s.scalars(
            select(BlockedDate).where(BlockedDate.day >= now().date() - timedelta(days=1)).order_by(BlockedDate.day))]}


def _has_photo(s, c: Calendar) -> bool:
    return bool(s.scalar(select(Calendar.photo.is_not(None)).where(Calendar.business_id == c.business_id)))


def _has_logo(s, biz: Business) -> bool:
    return bool(s.scalar(select(Business.logo.is_not(None)).where(Business.id == biz.id)))


@router.put("/calendar/page")
def save_page(data: PageIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    c = scheduling.get_calendar(s, business_id)
    c.title, c.intro, c.color, c.notify, c.slug = data.title.strip(), data.intro.strip(), data.color, data.notify, data.slug
    try:
        s.flush()
    except IntegrityError as e:
        if "calendars_slug_key" in str(e.orig):
            raise Problem("Another business has this link. Choose another name.", 409, field="slug")
        raise
    activity.record(s, "customer", "Booking page changed", data.slug, business_id)
    s.commit()
    return {"ok": True, "url": scheduling.page_url(c)}


@router.post("/calendar/photo")
def upload_photo(s: TenantDb, business_id: BusinessId, file: Annotated[UploadFile, File()]):
    ledger.lock_business(s, business_id)
    scheduling.get_calendar(s, business_id).photo = picture(file, (400, 400), "JPEG")
    s.commit()
    return {"ok": True}


@router.delete("/calendar/photo")
def delete_photo(s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    scheduling.get_calendar(s, business_id).photo = None
    s.commit()
    return {"ok": True}


@router.get("/calendar/photo")
def photo(s: TenantDb, business_id: BusinessId):
    return _image(s.scalar(select(Calendar.photo).where(Calendar.business_id == business_id)), "jpeg")


def _image(data: bytes | None, kind: str) -> Response:
    if not data:
        raise Problem("No picture.", 404)
    return Response(data, media_type=f"image/{kind}")


@router.put("/calendar")
def save_calendar(data: CalendarIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    scheduling.save_calendar(s, scheduling.get_calendar(s, business_id), data)
    activity.record(s, "customer", "Booking settings changed", "open" if data.enabled else "closed", business_id)
    s.commit()
    return {"ok": True}


@router.post("/services")
def add_service(data: ServiceIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    if s.scalar(select(func.count()).select_from(Service).where(Service.active)) >= 50:
        raise Problem("You can have up to 50 meeting types.")
    x = Service(id=uuid4(), business_id=business_id)
    with s.no_autoflush:
        scheduling.fill_service(s, x, data)
    s.add(x)
    s.commit()
    return {"id": x.id}


@router.put("/services/{id}")
def change_service(id: UUID, data: ServiceIn, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    x = find(s, Service, id)
    with s.no_autoflush:
        scheduling.fill_service(s, x, data)
    s.commit()
    return {"ok": True}


class InviteToBook(BaseModel):
    key: Key
    smtp_account_id: UUID
    emails: str = Field(min_length=3, max_length=40_000)
    message: str = Field(default="", max_length=2000)


@router.post("/services/{id}/invite")
def invite(id: UUID, data: InviteToBook, s: TenantDb, business_id: BusinessId):
    """Email people a link to choose a time themselves."""
    wanted = bulk.addresses(data.emails)

    def make():
        x, c, biz = find(s, Service, id, active=True), scheduling.get_calendar(s, business_id), s.get_one(Business, business_id)
        bulk.allowed(biz, len(wanted))
        if c.taken_down_at or not _is_open(c, biz):
            raise Problem("Open online booking first, so that people can choose a time.", 409)
        m = Mailing(id=uuid4(), business_id=business_id, subject=f"Choose a time: {x.name} with {biz.name}"[:200], body=data.message.strip(), url=scheduling.page_url(c, x))
        s.add(m)
        s.flush()
        result = bulk.queue(s, business_id, data.smtp_account_id, wanted, "meet", Send.mailing_id, m.id, "invitation")
        activity.record(s, "customer", "Emails queued", f"{result['queued']} invitations to book", business_id)
        return result
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


class Block(BaseModel):
    first: date
    last: date | None = None
    note: str = Field(default="", max_length=100)
    hours: DayHours = []  # open only then; none means closed


@router.post("/blocked-dates")
def block(data: Block, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    c = scheduling.get_calendar(s, business_id)
    last = data.last or data.first
    if last < data.first or (last - data.first).days > 366:
        raise Problem("The last day must be after the first day, within one year.", field="last")
    for n in range((last - data.first).days + 1):
        s.merge(BlockedDate(business_id=business_id, day=data.first + timedelta(days=n), note=data.note.strip(),
                            hours=[list(x) for x in data.hours]))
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
            "source": a.source, "requested_start": a.requested_start, "email_problem": a.email_problem, "sync_problem": a.sync_problem,
            "past": a.starts_at <= now(), "taken_down": a.taken_down_at is not None, "way": a.way, "guests": a.guests}


# What waits for an answer from the business.
ASKS = or_(Appointment.requested_start.is_not(None), Appointment.status == "pending")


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
            query = query.where(ASKS)
    if q.strip():
        query = query.where(or_(Appointment.client_name.ilike(like(q)), Appointment.client_email.ilike(like(q)),
                                Appointment.client_phone.ilike(like(q))))
    rows, more = page(s, query, p)
    return {"rows": [row(a) for a, in rows], "more": more, "timezone": s.get_one(Business, business_id).timezone,
            "has_services": bool(s.scalar(select(Service.id).where(Service.active).limit(1)))}


@router.get("/appointments/between")
def between(first: date, last: date, s: TenantDb, business_id: BusinessId):
    """For the calendar view. Cancelled ones are left out."""
    if not 0 <= (last - first).days <= 62:
        raise Problem("Choose up to two months.")
    zone = ZoneInfo(s.get_one(Business, business_id).timezone)
    at = lambda day: datetime.combine(day, datetime.min.time(), zone)
    rows = s.scalars(select(Appointment).where(Appointment.status != "cancelled", Appointment.starts_at >= at(first),
                                               Appointment.starts_at < at(last + timedelta(days=1))).order_by(Appointment.starts_at))
    days = s.scalars(select(BlockedDate).where(BlockedDate.day >= first, BlockedDate.day <= last))
    return {"timezone": zone.key, "rows": [row(a) for a in rows], "days": [{"day": d.day, "note": d.note, "hours": d.hours} for d in days]}


@router.get("/appointments/times")
def times(service_id: UUID, day: date, s: TenantDb, business_id: BusinessId):
    """Free times on one day, as a help. The business may also book any other free time."""
    c = s.get(Calendar, business_id)
    if not c:
        return {"times": []}
    outside.refresh_busy(business_id, 60)
    free = scheduling.free_times(s, c, scheduling.rules(c, find(s, Service, service_id)), day, 1)
    return {"times": free.get(day.isoformat(), [])}


class BookIn(Client):
    key: Key
    service_id: UUID
    start: datetime
    smtp_account_id: UUID
    note: str = Field(default="", max_length=1000)
    way: Kind | None = None
    address: str = Field(default="", max_length=300)
    link: questions.Link = ""
    guests: list[Guest] = Field(default=[], max_length=scheduling.MOST_GUESTS)


@router.post("/appointments")
def create(data: BookIn, s: TenantDb, business_id: BusinessId):
    def make():
        biz, c = s.get_one(Business, business_id), scheduling.get_calendar(s, business_id)
        service = find(s, Service, data.service_id, active=True)
        a = scheduling.book(s, biz, c, service, _local(c, data.start), data, "form", data.smtp_account_id, data.note,
                            way=data.way, address=data.address, link=data.link, guests=data.guests)
        return {"id": str(a.id)}
    result = once(s, business_id, data.key, make)
    s.commit()
    _start(s, result["id"])
    return result


@router.get("/appointments/{id}")
def get(id: UUID, s: TenantDb, business_id: BusinessId):
    a = find(s, Appointment, id)
    sends = s.scalars(select(Send).where(Send.appointment_id == id).order_by(Send.created_at.desc(), Send.id)).all()
    return row(a) | {"note": a.note, "url": appointment_url(a), "timezone": s.get_one(Business, business_id).timezone,
                     "minutes": int((a.ends_at - a.starts_at).total_seconds() // 60), "answers": a.answers, "client_zone": a.client_zone,
                     "price": a.price, "currency": a.currency, "how": " ".join(way_lines(a, s.get_one(Business, business_id))[1]), "service_id": a.service_id, "proposal": _proposal_of(s, a.proposal_id),
                     "sends": [send_row(x) for x in sends]}


def _locked(s, business_id: UUID, id: UUID) -> tuple[Appointment, Calendar]:
    ledger.lock_business(s, business_id)
    return find(s, Appointment, id), s.get_one(Calendar, business_id)


class Cancel(BaseModel):
    message: str = Field(default="", max_length=1000)


@router.post("/appointments/{id}/cancel")
def cancel(id: UUID, s: TenantDb, business_id: BusinessId, data: Cancel | None = None):
    a, c = _locked(s, business_id, id)
    scheduling.cancel(s, a, c, by_client=False, message=data.message if data else "")
    s.commit()
    _start(s, id)
    return {"ok": True}


@router.post("/appointments/{id}/accept")
def accept(id: UUID, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.accept(s, a, c)
    s.commit()
    _start(s, id)
    return {"ok": True}


class NewWay(Way):
    message: str = Field(default="", max_length=1000)


@router.post("/appointments/{id}/way")
def change_way(id: UUID, data: NewWay, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.change_way(s, a, c, data, data.message)
    s.commit()
    _start(s, id)
    return {"ok": True}


class Guests(BaseModel):
    guests: list[Guest] = Field(max_length=scheduling.MOST_GUESTS)


@router.post("/appointments/{id}/guests")
def set_guests(id: UUID, data: Guests, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.set_guests(s, a, c, data.guests)
    s.commit()
    _start(s, id)
    return {"ok": True}


@router.post("/appointments/{id}/confirmation")
def confirm_again(id: UUID, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.confirm_again(s, a, c)
    s.commit()
    _start(s, id)
    return {"ok": True}


class Move(BaseModel):
    start: datetime
    message: str = Field(default="", max_length=1000)


@router.post("/appointments/{id}/move")
def move(id: UUID, data: Move, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.move(s, a, c, _local(c, data.start), data.message)
    s.commit()
    _start(s, id)
    return {"ok": True}


class Decide(BaseModel):
    accept: bool


@router.post("/appointments/{id}/request")
def decide(id: UUID, data: Decide, s: TenantDb, business_id: BusinessId):
    a, c = _locked(s, business_id, id)
    scheduling.decide(s, a, c, data.accept)
    s.commit()
    _start(s, id)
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

def _open_calendar(s, key: str) -> tuple[Calendar, Business]:
    """`key` is the readable name in the address, or the token of an older link."""
    c = s.scalar(select(Calendar).where(Calendar.public_token == key)) or s.scalar(select(Calendar).where(Calendar.slug == key.lower()))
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
    service = s.scalar(select(Service.id).where(Service.business_id == biz.id, Service.active, Service.listed).limit(1))
    return scheduling.page_url(c) if service else None


def _shown_proposal(s, token: str, business_id: UUID) -> ProposalVersion | None:
    """The proposal that a visitor came from, only if it belongs to this business and its page is open."""
    v = s.scalar(select(ProposalVersion).where(ProposalVersion.public_token == token, ProposalVersion.business_id == business_id)) if token else None
    return v if v and v.status != "draft" and not v.taken_down_at else None


def _shown_ways(ways: list[dict]) -> list[dict]:
    """What a visitor may know before booking. The video link comes with the confirmation."""
    return [{k: v for k, v in w.items() if k != "link"} for w in ways]


def _shown_service(x: Service, currency: str) -> dict:
    return {"id": x.id, "slug": x.slug, "name": x.name, "minutes": x.minutes, "description": x.description, "ways": _shown_ways(x.ways),
            "price": x.price, "currency": currency, "questions": x.questions, "needs_approval": x.needs_approval,
            "days_ahead": x.days_ahead or limits()["booking_days_ahead"]}


@router.get("/public/booking/{token}")
def booking_page(token: str, request: Request, proposal: str = "", type: str = ""):
    """With `type`, only that meeting type, also when it is not on the page."""
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        c, biz = _open_calendar(s, token)
        found = select(Service).where(Service.business_id == biz.id, Service.active)
        services = s.scalars(found.where(Service.slug == type) if type else found.where(Service.listed).order_by(Service.created_at)).all()
        if type and not services:
            raise Problem("This meeting type is not available.", 404)
        about = _shown_proposal(s, proposal, biz.id)
        return {"business": _business(biz), "timezone": c.timezone, "open": _is_open(c, biz), "slug": c.slug,
                "title": c.title, "intro": c.intro, "color": c.color, "has_photo": _has_photo(s, c), "has_logo": _has_logo(s, biz),
                "proposal": {"title": about.title, "client_name": about.client_name} if about else None,
                "listed": s.scalar(select(func.count()).select_from(Service).where(Service.business_id == biz.id, Service.active, Service.listed)),
                "zones": zones()[0], "captcha_key": live().turnstile_site_key, "services": [_shown_service(x, biz.currency) for x in services]}


@router.get("/public/booking/{token}/photo")
def page_photo(token: str, request: Request):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        return _image(_open_calendar(s, token)[0].photo, "jpeg")


@router.get("/public/booking/{token}/logo")
def page_logo(token: str, request: Request):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        return _image(_open_calendar(s, token)[1].logo, "png")


Days = Annotated[int, Field(ge=1, le=45)]


def _free(s, c: Calendar, r: scheduling.Rules, first: date | None, days: int, skip: UUID | None = None) -> dict:
    """Free times by day, from `first` or today."""
    earliest = today(c.timezone)
    first = min(max(first or earliest, earliest), earliest + timedelta(days=400))
    return {"days": scheduling.free_times(s, c, r, first, days, skip)}


@router.get("/public/booking/{token}/times")
def booking_times(token: str, service_id: UUID, request: Request, first: date | None = None, days: Days = 7):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        c, biz = _open_calendar(s, token)
        if not _is_open(c, biz):
            return {"days": {}}
        outside.refresh_busy(biz.id, 60)
        return _free(s, c, scheduling.rules(c, find(s, Service, service_id, business_id=biz.id, active=True)), first, days)


class PublicBooking(Client):
    key: Key
    service_id: UUID
    start: datetime
    way: Kind | None = None
    address: str = Field(default="", max_length=300)  # for a visit to the client
    answers: questions.Answers = {}
    zone: str = Field(default="", max_length=60)
    captcha: str = Field(default="", max_length=4000)
    proposal: str = Field(default="", max_length=100)  # the private link that the visitor came from
    company: str = Field(default="", max_length=200)  # hidden field that only bots fill in

    @field_validator("zone")
    @classmethod
    def known(cls, v: str) -> str:
        try:
            return read_zone(v) if v else ""
        except ValueError:
            return ""  # a browser with an unknown zone still books


def _tell(news: tuple | None) -> None:
    if news:
        start_task(system_email, *news)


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
        outside.refresh_busy(biz.id, 10)
        news = []

        def make():
            s.refresh(biz)
            if not _is_open(c, biz):
                raise Problem("This business is not taking online bookings now.", 409)
            service = find(s, Service, data.service_id, business_id=biz.id, active=True)
            if s.scalar(select(func.count()).select_from(Appointment).where(
                    Appointment.business_id == biz.id, Appointment.client_email == data.client_email,
                    Appointment.status != "cancelled", Appointment.starts_at > now())) >= limits()["booking_open_per_email"]:
                raise Problem("There are already several bookings with this email address. Contact the business to add more.", 409)
            answers = questions.read(service.questions, data.answers)
            if not scheduling.is_free(s, c, scheduling.rules(c, service), data.start):
                raise Problem(scheduling.CLASH, 409)
            a = scheduling.book(s, biz, c, service, data.start, data, "link", c.smtp_account_id, soft=True, way=data.way, address=data.address,
                                answers=answers, zone=data.zone, ask=service.needs_approval)
            about = _shown_proposal(s, data.proposal, biz.id)
            a.proposal_id = about.proposal_id if about else None
            activity.record(s, "visitor", "Appointment booked", "", biz.id)
            confirmation = s.scalar(select(Send).where(Send.appointment_id == a.id, Send.kind.in_(["booking", "asked"])))
            held = sender.waiting_for(s, confirmation) if confirmation else None
            news.append(scheduling.news(biz, c, a, "A client asks for a booking" if service.needs_approval else "New booking"))
            return {"token": a.public_token, "emailed": not a.email_problem, "late": held is not None, "id": str(a.id),
                    "pending": service.needs_approval, "next": service.after_url}
        result = once(s, biz.id, f"public:{data.key}"[:80], make)
        s.commit()
        _start(s, UUID(result["id"]))
    for x in news:  # empty after a double click
        _tell(x)
    return {k: result.get(k, "" if k == "next" else False) for k in ("token", "emailed", "late", "pending", "next")}


def _public(s, token: str) -> tuple[Appointment, Calendar, Business, Service]:
    a = s.scalar(select(Appointment).where(Appointment.public_token == token))
    if not a or a.taken_down_at:
        raise Problem("This appointment is not available.", 404)
    return a, s.get_one(Calendar, a.business_id), s.get_one(Business, a.business_id), s.get_one(Service, a.service_id)


@router.get("/public/appointments/{token}")
def appointment_page(token: str, request: Request):
    """Opening the page changes nothing, because mail apps open links by themselves."""
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        a, c, biz, x = _public(s, token)
        upi = upi_link(biz.upi_id, biz.name, a.price, a.service_name) if a.price and a.currency == "INR" and biz.upi_id else ""
        pay = {"upi": upi, "qr": qr_data_uri(upi), "link": biz.payment_link} if a.price and x.show_payment and (upi or biz.payment_link) else None
        return {"business": _business(biz), "timezone": c.timezone, "zone": a.client_zone, "service": a.service_name, "starts_at": a.starts_at,
                "ends_at": a.ends_at, "status": a.status, "requested_start": a.requested_start, "past": a.starts_at <= now(), "ended": a.ends_at <= now(), "way": a.way,
                "price": a.price, "currency": a.currency, "pay": pay if a.status in ("booked", "confirmed") else None,
                "can_change": scheduling.can_change(a, x), "moves": x.client_moves, "days_ahead": x.days_ahead or limits()["booking_days_ahead"],
                "message": a.message if a.status == "cancelled" else ""}


@router.get("/public/appointments/{token}/event.ics")
def appointment_file(token: str, request: Request):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        a, _, biz, _ = _public(s, token)
        if a.status not in ("booked", "confirmed"):
            raise Problem("This appointment is not booked.", 409)
        return ics(calendar_file(a, biz, biz.name, biz.email, a.client_email))


def ics(text: str) -> Response:
    return Response(text, media_type="text/calendar; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="event.ics"'})


def _length(a: Appointment) -> int:
    return int((a.ends_at - a.starts_at).total_seconds() // 60)


@router.get("/public/appointments/{token}/times")
def new_times(token: str, request: Request, first: date | None = None, days: Days = 7):
    rate_limit("booking-view", client_ip(request), 120, 60)
    with system_session() as s:
        a, c, _, x = _public(s, token)
        outside.refresh_busy(a.business_id, 60)
        return _free(s, c, scheduling.rules(c, x, _length(a)), first, days, a.id)


class Reply(BaseModel):
    action: Annotated[str, Field(pattern="^(confirm|cancel|new_time)$")]
    start: datetime | None = None


@router.post("/public/appointments/{token}")
def reply(token: str, data: Reply, request: Request):
    rate_limit("appointment-reply", client_ip(request), 30, 3600)
    rate_limit("appointment-one", token, 20, 86400)
    news = None
    with system_session() as s:
        a, c, biz, x = _public(s, token)
        if data.action == "new_time":
            outside.refresh_busy(biz.id, 10)
        ledger.lock_business(s, biz.id)
        s.refresh(a)
        if biz.status != "active":
            raise Problem("Contact the business to change this appointment.", 403)
        if a.starts_at <= now():
            raise Problem("This appointment has already started.", 409)
        if a.status == "cancelled" and data.action != "cancel":
            raise Problem("This appointment was cancelled.", 409)
        if data.action != "confirm" and a.status != "cancelled" and not scheduling.can_change(a, x):
            raise Problem(f"It is too late to change this here. Contact {biz.name}.", 409)
        if data.action == "confirm":
            if a.status == "pending":
                raise Problem("The business has not accepted this booking yet.", 409)
            a.status = "confirmed"
        elif data.action == "cancel":
            if a.status != "cancelled":
                news = scheduling.news(biz, c, a, "A client cancelled")
            scheduling.cancel(s, a, c, by_client=True)
        else:
            if not data.start or not data.start.tzinfo or not scheduling.is_free(s, c, scheduling.rules(c, x, _length(a)), data.start, a.id):
                raise Problem(scheduling.CLASH, 409)
            if a.status == "pending":  # not accepted yet, so it just asks for another time
                a.starts_at, a.ends_at = data.start, data.start + (a.ends_at - a.starts_at)
                scheduling._save(s)
                news = scheduling.news(biz, c, a, "A client changed the time of a booking that waits for you")
            elif x.client_moves:
                scheduling.move(s, a, c, data.start)
                activity.record(s, "visitor", "Appointment moved by client", "", biz.id)
                news = scheduling.news(biz, c, a, "A client moved an appointment")
            else:
                a.requested_start = data.start
                news = scheduling.news(biz, c, a, "A client asks for a new time")
        s.commit()
        _start(s, a.id)
    _tell(news)
    return {"ok": True}
