"""One calendar per business: free times, booking, changes and reminders."""
import secrets
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import activity, invoicing, sender
from .config import limits
from .errors import Problem
from .invoicing import Email
from .models import Appointment, BlockedDate, Business, Calendar, Send, Service
from .services import live
from .timeutil import moment_of, now

REMIND_BEFORE = timedelta(hours=24)
DEFAULT_HOURS = [[["10:00", "18:00"]]] * 6 + [[]]
CLASH = "That time was just taken. Choose another time."


def get_calendar(s, business_id: UUID) -> Calendar:
    """The business must be locked when this may create the calendar."""
    c = s.get(Calendar, business_id)
    if not c:
        c = Calendar(business_id=business_id, public_token=secrets.token_urlsafe(16), hours=DEFAULT_HOURS)
        s.add(c)
        s.flush()
    return c


def _windows(c: Calendar, day: date) -> list[tuple[datetime, datetime]]:
    zone = ZoneInfo(c.timezone)
    # In UTC, so that lengths stay right on a night when the clocks change.
    at = lambda v: datetime.combine(day, time.fromisoformat(v), zone).astimezone(UTC)
    return [(at(a), at(b)) for a, b in c.hours[day.weekday()]]


def _busy(s, business_id: UUID, start: datetime, end: datetime, skip: UUID | None = None) -> list[tuple[datetime, datetime]]:
    q = select(Appointment.starts_at, Appointment.ends_at).where(
        Appointment.business_id == business_id, Appointment.status != "cancelled",
        Appointment.starts_at < end, Appointment.ends_at > start)
    return [tuple(r) for r in s.execute(q.where(Appointment.id != skip) if skip else q)]


def free_times(s, c: Calendar, minutes: int, first: date, days: int, skip: UUID | None = None) -> dict[str, list[datetime]]:
    """Bookable start times per day, for people outside the business."""
    zone = ZoneInfo(c.timezone)
    earliest = now() + timedelta(minutes=limits()["booking_notice_minutes"])
    last = now().astimezone(zone).date() + timedelta(days=limits()["booking_days_ahead"])
    range_start = datetime.combine(first, time(), zone)
    busy = _busy(s, c.business_id, range_start, range_start + timedelta(days=days + 1), skip)
    blocked = set(s.scalars(select(BlockedDate.day).where(BlockedDate.business_id == c.business_id)))
    step, length, out = timedelta(minutes=30 if minutes >= 30 else 15), timedelta(minutes=minutes), {}
    for n in range(days):
        day = first + timedelta(days=n)
        if day > last or day in blocked:
            continue
        times = []
        for start, end in _windows(c, day):
            at = start
            while at + length <= end:
                if at >= earliest and not any(a < at + length and b > at for a, b in busy):
                    times.append(at.astimezone(zone))
                at += step
        if times:
            out[day.isoformat()] = times
    return out


def is_free(s, c: Calendar, minutes: int, start: datetime, skip: UUID | None = None) -> bool:
    day = start.astimezone(ZoneInfo(c.timezone)).date()
    return any(t.astimezone(UTC) == start for t in free_times(s, c, minutes, day, 1, skip).get(day.isoformat(), []))


def _save(s, problem: str = CLASH) -> None:
    """The database has the last word on double-booking."""
    try:
        s.flush()
    except IntegrityError as e:
        if "appointments_no_overlap" in str(e.orig):
            raise Problem(problem, 409)
        raise


class Client(BaseModel):
    client_name: str = Field(min_length=1, max_length=120)
    client_email: Email
    client_phone: str = Field(default="", max_length=30)


def _reminder_time(a: Appointment) -> datetime | None:
    """None when the appointment is less than a day away: the confirmation is enough."""
    at = a.starts_at - REMIND_BEFORE
    return at if at > now() else None


def _open_reminder(s, a: Appointment) -> Send | None:
    return s.scalar(select(Send).where(Send.appointment_id == a.id, Send.kind == "reminder", Send.status == "queued")
                    .with_for_update())


def _emails(s, a: Appointment, account, kinds: list[str]) -> None:
    for kind in kinds:
        # The reminder gets its own batch. Its email is held now, so it is sure to be there later.
        sender.queue(s, account, [{"kind": kind, "appointment_id": a.id, "to_email": a.client_email,
                                   "not_before": _reminder_time(a) if kind == "reminder" else None}])


def book(s, biz: Business, c: Calendar, service: Service, start: datetime, client: Client, source: str,
         account_id: UUID | None, note: str = "", soft: bool = False) -> Appointment:
    """The business must be locked. With `soft`, the booking stands even if no email can be sent."""
    if biz.status != "active":
        raise Problem("This business is not taking bookings now.", 403)
    if start <= now():
        raise Problem("Choose a time in the future.")
    a = Appointment(id=uuid4(), business_id=biz.id, service_id=service.id, service_name=service.name, starts_at=start,
                    ends_at=start + timedelta(minutes=service.minutes), client_name=client.client_name.strip(),
                    client_email=client.client_email, client_phone=client.client_phone.strip(), note=note.strip(),
                    source=source, public_token=secrets.token_urlsafe(24))
    s.add(a)
    _save(s)
    kinds = ["booking"] + (["reminder"] if _reminder_time(a) else [])
    try:
        with s.begin_nested():
            _check_can_email(s, a)
            _emails(s, a, sender.usable_account(s, account_id), kinds)
    except Problem as e:
        if not soft:
            raise
        a.email_problem = e.message
    return a


def _check_can_email(s, a: Appointment) -> None:
    why = sender.blocked_emails(s, a.business_id, [a.client_email]).get(a.client_email)
    if why:
        raise Problem(f"{a.client_email} " + ("opted out of your emails." if why == "opt_out" else "bounced before."), 409)


def _notify(s, a: Appointment, c: Calendar, kinds: list[str]) -> None:
    """Tell the client if we can. The change to the calendar stands either way."""
    account_id = s.scalar(select(Send.smtp_account_id).where(Send.appointment_id == a.id).limit(1)) or c.smtp_account_id
    try:
        with s.begin_nested():
            _check_can_email(s, a)
            _emails(s, a, sender.usable_account(s, account_id), kinds)
        a.email_problem = ""
    except Problem as e:
        a.email_problem = e.message


def confirm_again(s, a: Appointment, c: Calendar) -> None:
    """The same confirmation once more, for example after it bounced."""
    if a.status == "cancelled" or a.starts_at <= now() or a.taken_down_at:
        raise Problem("This appointment is over, cancelled or taken down.", 409)
    if s.scalar(select(Send.id).where(Send.appointment_id == a.id, Send.kind != "reminder", Send.status.in_(["queued", "sending", "unknown"])).limit(1)):
        raise Problem("An email about this appointment is still waiting or unclear.", 409)
    _check_can_email(s, a)
    account_id = s.scalar(select(Send.smtp_account_id).where(Send.appointment_id == a.id).order_by(Send.created_at.desc()).limit(1)) or c.smtp_account_id
    _emails(s, a, sender.usable_account(s, account_id), ["booking"])
    a.email_problem = ""


def cancel(s, a: Appointment, c: Calendar, by_client: bool) -> None:
    """The business must be locked."""
    if a.status == "cancelled":
        return
    if a.starts_at <= now():
        raise Problem("This appointment has already started.", 409)
    a.status, a.requested_start = "cancelled", None
    a.sequence += 1
    for x in s.scalars(select(Send).where(Send.appointment_id == a.id, Send.status == "queued").with_for_update()):
        sender.finish(s, x, "cancelled", response="The appointment was cancelled")
    if by_client:
        activity.record(s, "visitor", "Appointment cancelled by client", "", a.business_id)
    else:
        _notify(s, a, c, ["cancel"])


def move(s, a: Appointment, c: Calendar, start: datetime) -> None:
    """The business must be locked."""
    if a.status == "cancelled":
        raise Problem("This appointment was cancelled.", 409)
    if start <= now():
        raise Problem("Choose a time in the future.")
    length = a.ends_at - a.starts_at
    a.starts_at, a.ends_at, a.requested_start, a.status = start, start + length, None, "booked"
    a.sequence += 1
    _save(s, "Another appointment is already at that time.")
    kinds, waiting, at = ["change"], _open_reminder(s, a), _reminder_time(a)
    if waiting and at:
        waiting.not_before = at
    elif waiting:
        sender.finish(s, waiting, "cancelled", response="The new time is less than a day away")
    elif at and not s.scalar(select(Send.id).where(Send.appointment_id == a.id, Send.kind == "reminder", Send.status != "cancelled")):
        kinds.append("reminder")
    s.flush()
    _notify(s, a, c, kinds)


def decide(s, a: Appointment, c: Calendar, accept: bool) -> None:
    """Answer a client's request for a new time. The business must be locked."""
    if not a.requested_start or a.status == "cancelled":
        raise Problem("There is no request to answer.", 409)
    if accept:
        move(s, a, c, a.requested_start)
    else:
        a.requested_start = None
        _notify(s, a, c, ["kept"])


# --- CSV ----------------------------------------------------------------------------------

FIELDS = {
    "client_name": ("Client name", True, ("client name", "client", "customer", "customer name", "name")),
    "client_email": ("Client email", True, ("client email", "email", "customer email", "email address", "e-mail")),
    "client_phone": ("Phone", False, ("phone", "mobile", "client phone", "phone number")),
    "service": ("Service", True, ("service", "appointment", "type", "treatment")),
    "date": ("Date", True, ("date", "day", "appointment date")),
    "time": ("Time", True, ("time", "start", "start time", "appointment time")),
}


def _clock(value: str) -> time:
    for f in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p", "%H:%M:%S"):
        try:
            return datetime.strptime(value.strip().upper().replace(".", ":"), f).time()
        except ValueError:
            pass
    raise Problem(f"Time “{value}” is not a time. Use a form like 14:30 or 2:30 PM.")


def preview(s, c: Calendar, content: str, mapping: dict[str, str]) -> list[dict]:
    """Checks every row, including clashes with the calendar and with other rows in the file."""
    services = {x.name.lower(): x for x in s.scalars(select(Service).where(Service.business_id == c.business_id, Service.active))}
    blocked = set(s.scalars(select(BlockedDate.day).where(BlockedDate.business_id == c.business_id)))
    taken, out = [], []
    for n, row in enumerate(invoicing.mapped_rows(content, mapping, FIELDS), start=2):
        v = {f: row.get(mapping.get(f) or "", "").strip() for f in FIELDS}
        errors = [f"{FIELDS[f][0]} is empty." for f in FIELDS if FIELDS[f][1] and not v[f]]
        warnings, start, service, day = [], None, services.get(v["service"].lower()), None
        if v["service"] and not service:
            errors.append(f"There is no service called “{v['service']}”.")
        if v["client_email"]:
            try:
                v["client_email"] = TypeAdapter(Email).validate_python(v["client_email"])
            except ValidationError:
                errors.append("Client email is not a valid email address.")
        if max(len(v["client_name"]) - 120, len(v["client_phone"]) - 30) > 0:
            errors.append("The name or phone is too long.")
        try:
            day = invoicing.parse_date(v["date"], "Date")
            if day and v["time"]:
                start = moment_of(day, _clock(v["time"]), c.timezone)
        except Problem as e:
            errors.append(e.message)
        if start and start <= now():
            errors.append("The time is in the past.")
        elif start and service and not errors:
            end = start + timedelta(minutes=service.minutes)
            if _busy(s, c.business_id, start, end):
                errors.append("Clashes with an appointment in your calendar.")
            other = next((r for a, b, r in taken if a < end and b > start), None)
            if other:
                errors.append(f"Clashes with row {other} in this file.")
            if day in blocked:
                warnings.append("You blocked this date.")
            elif not any(a <= start and end <= b for a, b in _windows(c, day)):
                warnings.append("Outside your working hours.")
            if not errors:
                taken.append((start, end, n))
        out.append({"row": n, "errors": errors, "warnings": warnings, "values": v, "start": start, "service": service})
    return out


# --- Settings -----------------------------------------------------------------------------

class CalendarIn(BaseModel):
    """The hours and the online booking are saved on their own. What is left out stays as it is."""
    enabled: bool | None = None
    smtp_account_id: UUID | None = None
    hours: list[list[tuple[str, str]]] | None = Field(default=None, min_length=7, max_length=7)


def save_calendar(s, c: Calendar, d: CalendarIn) -> None:
    for day in d.hours or []:
        last = time(0)
        try:
            for a, b in day:
                a, b = time.fromisoformat(a), time.fromisoformat(b)
                if a >= b or a < last:
                    raise Problem("Each opening time must be before its closing time, and times must not overlap.", field="hours")
                last = b
        except ValueError:
            raise Problem("Enter times like 10:00.", field="hours")
    hours = c.hours if d.hours is None else [[list(x) for x in day] for day in d.hours]
    if (d.enabled or d.enabled is None and c.enabled) and not any(hours):
        raise Problem("Add working hours first." if d.enabled else "Clients can book online, so keep at least one day open, or close online booking first.",
                      field="hours")
    if d.enabled is not None:
        if d.enabled or d.smtp_account_id:
            sender.usable_account(s, d.smtp_account_id)
        if d.enabled and not s.scalar(select(Service.id).where(Service.business_id == c.business_id, Service.active).limit(1)):
            raise Problem("Add a service first.")
        if d.enabled and not (live().captcha_ready and "booking" not in s.get_one(Business, c.business_id).features_off):
            raise Problem("Online booking is not switched on yet. Contact us.", 409)
        c.enabled, c.smtp_account_id = d.enabled, d.smtp_account_id
    c.hours = hours


