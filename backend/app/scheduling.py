"""One calendar per business: meeting types, free times, booking, changes and reminders."""
import re
import secrets
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import activity, invoicing, outside, sender
from .config import limits, settings
from .errors import Problem
from .invoicing import Email
from .models import Appointment, BlockedDate, Business, Calendar, Connection, Send, Service
from .questions import Color, Link, Questions, Reminders
from .services import live
from .timeutil import moment_of, now

DEFAULT_HOURS = [[["10:00", "18:00"]]] * 6 + [[]]
CLASH = "That time was just taken. Choose another time."
MOST_GUESTS = 15


def slugify(name: str, empty: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain)[:40].strip("-")
    return slug if len(slug) > 1 else empty


def get_calendar(s, business_id: UUID) -> Calendar:
    """The business must be locked when this may create the calendar."""
    c = s.get(Calendar, business_id)
    if c:
        return c
    slug = slugify(s.get_one(Business, business_id).name, "book")
    for name in (slug, f"{slug}-{secrets.token_hex(3)}"):  # row rules hide the other businesses, so just try
        try:
            with s.begin_nested():
                c = Calendar(business_id=business_id, public_token=secrets.token_urlsafe(16), hours=DEFAULT_HOURS, slug=name)
                s.add(c)
                s.flush()
            return c
        except IntegrityError as e:
            if "calendars_slug_key" not in str(e.orig):
                raise
    raise Problem("Try again.", 409)


def page_url(c: Calendar, service: Service | None = None) -> str:
    return f"{settings().public_url}/book/{c.slug}" + (f"/{service.slug}" if service else "")


# --- Free times ---------------------------------------------------------------------------

@dataclass
class Rules:
    """When a meeting type can be booked. `minutes` can differ for an appointment booked before a change."""
    minutes: int
    step: int
    gap: int
    notice: int
    days_ahead: int
    hours: list
    per_day: int | None
    service_id: UUID


def rules(c: Calendar, x: Service, minutes: int | None = None) -> Rules:
    minutes = minutes or x.minutes
    return Rules(minutes, x.step_minutes or (30 if minutes >= 30 else 15), x.gap_minutes,
                 limits()["booking_notice_minutes"] if x.notice_minutes is None else x.notice_minutes,
                 x.days_ahead or limits()["booking_days_ahead"], x.hours or c.hours, x.per_day, x.id)


def _windows(c: Calendar, hours: list, day: date) -> list[tuple[datetime, datetime]]:
    zone = ZoneInfo(c.timezone)
    # In UTC, so that lengths stay right on a night when the clocks change.
    at = lambda v: datetime.combine(day, time.fromisoformat(v), zone).astimezone(UTC)
    return [(at(a), at(b)) for a, b in hours]


def _special(s, c: Calendar, first: date, last: date) -> dict[date, list]:
    """Days that do not follow the weekly hours. An empty list means closed."""
    return dict(s.execute(select(BlockedDate.day, BlockedDate.hours).where(
        BlockedDate.business_id == c.business_id, BlockedDate.day >= first, BlockedDate.day <= last)).all())


def _busy(s, business_id: UUID, start: datetime, end: datetime, skip: UUID | None = None, gap: int = 0) -> list[tuple]:
    """What is booked, with the break that is needed around it, and its meeting type."""
    reach = timedelta(minutes=240)  # the longest break
    q = select(Appointment.starts_at, Appointment.ends_at, Service.gap_minutes, Appointment.service_id).join(
        Service, Service.id == Appointment.service_id).where(
        Appointment.business_id == business_id, Appointment.status != "cancelled",
        Appointment.starts_at < end + reach, Appointment.ends_at > start - reach)
    return [(a, b, timedelta(minutes=max(gap, g)), x) for a, b, g, x in s.execute(q.where(Appointment.id != skip) if skip else q)]


def free_times(s, c: Calendar, r: Rules, first: date, days: int, skip: UUID | None = None) -> dict[str, list[datetime]]:
    """Bookable start times per day of the business, for people outside it."""
    zone = ZoneInfo(c.timezone)
    earliest = now() + timedelta(minutes=r.notice)
    last = now().astimezone(zone).date() + timedelta(days=r.days_ahead)
    range_start = datetime.combine(first, time(), zone)
    busy = _busy(s, c.business_id, range_start, range_start + timedelta(days=days + 1), skip, r.gap)
    special = _special(s, c, first, first + timedelta(days=days))
    busy += [(a, b, timedelta(minutes=r.gap), None) for a, b in outside.busy(
        s, c.business_id, range_start, range_start + timedelta(days=days + 1), s.get(Appointment, skip) if skip else None)]
    step, length, out = timedelta(minutes=r.step), timedelta(minutes=r.minutes), {}
    for n in range(days):
        day = first + timedelta(days=n)
        if day > last:
            break
        if r.per_day and sum(x == r.service_id and a.astimezone(zone).date() == day for a, _, _, x in busy) >= r.per_day:
            continue
        times = []
        for start, end in _windows(c, special.get(day, r.hours[day.weekday()]), day):
            at = start
            while at + length <= end:
                if at >= earliest and not any(a < at + length + gap and b + gap > at for a, b, gap, _ in busy):
                    times.append(at.astimezone(zone))
                at += step
        if times:
            out[day.isoformat()] = times
    return out


def is_free(s, c: Calendar, r: Rules, start: datetime, skip: UUID | None = None) -> bool:
    day = start.astimezone(ZoneInfo(c.timezone)).date()
    return any(t.astimezone(UTC) == start for t in free_times(s, c, r, day, 1, skip).get(day.isoformat(), []))


def _save(s, problem: str = CLASH) -> None:
    """The database has the last word on double-booking."""
    try:
        s.flush()
    except IntegrityError as e:
        if "appointments_no_overlap" in str(e.orig):
            raise Problem(problem, 409)
        raise


# --- How to meet --------------------------------------------------------------------------

Kind = Literal["phone", "video", "in_person", "client_place"]


class Way(BaseModel):
    """`caller` and `phone` are for a phone call, `link` or `make` for a video call and `address` for a place of the
    business. `make` is the connected account that makes a new link for each meeting. Empty means the phone number or address in Settings, and a video link that follows later."""
    kind: Kind
    caller: Literal["us", "client"] = "us"
    phone: str = Field(default="", max_length=30)
    link: Link = ""
    make: Literal["", "google", "microsoft", "zoom"] = ""
    address: str = Field(default="", max_length=300)

    def tidy(self) -> dict:
        keep = {"phone": ("caller", "phone") if self.caller == "client" else ("caller",), "video": ("link",), "in_person": ("address",)}
        if self.kind == "video" and self.make:
            return {"kind": "video", "link": "", "make": self.make}
        return {"kind": self.kind} | {k: getattr(self, k).strip() for k in keep.get(self.kind, ())}


def _way(biz: Business, x: Service, kind: str | None, phone: str, address: str, link: str = "") -> dict:
    """The chosen way to meet, with what the two sides need for it."""
    if not kind and len(x.ways) > 1:
        raise Problem("Choose how you want to meet.", field="way")
    way = next((w for w in x.ways if not kind or w["kind"] == kind), None)
    if not way:
        raise Problem("This meeting cannot be held in that way.", field="way")
    way = dict(way)
    if way["kind"] == "phone" and way["caller"] == "us" and len(re.sub(r"\D", "", phone)) < 6:
        raise Problem("A phone number is needed for the call.", field="client_phone")
    if way["kind"] == "phone" and way["caller"] == "client" and not (way["phone"] or biz.phone):
        raise Problem("There is no phone number to call. Add one in Settings.", field="way")
    if way["kind"] == "client_place":
        if not address.strip():
            raise Problem("An address is needed for the visit.", field="address")
        way["address"] = address.strip()
    if way["kind"] == "video" and link:
        way = {"kind": "video", "link": link}
    return way


# --- Booking ------------------------------------------------------------------------------

class Client(BaseModel):
    client_name: str = Field(min_length=1, max_length=120)
    client_email: Email
    client_phone: str = Field(default="", max_length=30)


class Guest(BaseModel):
    name: str = Field(default="", max_length=120)
    email: Email


def _reminder_times(a: Appointment) -> dict[int, datetime]:
    """Reminders that would already be late are left out: the confirmation is enough."""
    times = {m: a.starts_at - timedelta(minutes=m) for m in a.reminders}
    return {m: at for m, at in times.items() if at > now()}


def people(a: Appointment) -> list[str]:
    return [a.client_email, *(g["email"] for g in a.guests)]


def _emails(s, a: Appointment, account, kinds: list[str], to: list[str] | None = None) -> None:
    hold = {"not_before": now() + outside.HOLD} if outside.needs_link(a) and a.sync_at else {}
    for email in to or people(a):
        for kind in kinds:
            if kind != "reminder":
                sender.queue(s, account, [{"kind": kind, "appointment_id": a.id, "to_email": email, **(hold if kind in ("booking", "change") else {})}])
        if "reminder" in kinds:
            _remind(s, a, account, email)


def _remind(s, a: Appointment, account, email: str) -> None:
    """Bring the reminders for one person in line with the time. Each one gets its own batch, and its email is held
    now, so it is sure to be there later."""
    times = _reminder_times(a)
    have = {x.remind_minutes: x for x in s.scalars(select(Send).where(
        Send.appointment_id == a.id, Send.to_email == email, Send.kind == "reminder", Send.status != "cancelled").with_for_update())}
    for minutes, x in have.items():
        if x.status == "queued" and minutes in times:
            x.not_before = times[minutes]
        elif x.status == "queued":
            sender.finish(s, x, "cancelled", response="It is too late for this reminder at the new time")
    for minutes, at in times.items():
        if minutes not in have:
            sender.queue(s, account, [{"kind": "reminder", "appointment_id": a.id, "to_email": email, "not_before": at, "remind_minutes": minutes}])


def book(s, biz: Business, c: Calendar, service: Service, start: datetime, client: Client, source: str, account_id: UUID | None,
         note: str = "", soft: bool = False, way: str | None = None, address: str = "", link: str = "", guests: list[Guest] = (),
         answers: list[dict] = (), zone: str = "", ask: bool = False) -> Appointment:
    """The business must be locked. With `soft`, the booking stands even if no email can be sent. With `ask`, it waits
    for the business to say yes, but nobody else can take the time."""
    if biz.status != "active":
        raise Problem("This business is not taking bookings now.", 403)
    if start <= now():
        raise Problem("Choose a time in the future.")
    a = Appointment(id=uuid4(), business_id=biz.id, service_id=service.id, service_name=service.name, starts_at=start,
                    ends_at=start + timedelta(minutes=service.minutes), client_name=client.client_name.strip(),
                    client_email=client.client_email, client_phone=client.client_phone.strip(), note=note.strip(),
                    source=source, public_token=secrets.token_urlsafe(24), status="pending" if ask else "booked",
                    way=_way(biz, service, way, client.client_phone, address, link), answers=list(answers), client_zone=zone,
                    guests=_guests(client.client_email, guests), price=service.price, currency=biz.currency, reminders=service.reminders)
    s.add(a)
    _save(s)
    outside.touch(s, a)
    try:
        with s.begin_nested():
            _check_can_email(s, a)
            _emails(s, a, sender.usable_account(s, account_id), ["asked"] if ask else ["booking", "reminder"])
    except Problem as e:
        if not soft:
            raise
        a.email_problem = e.message
    return a


def _guests(client_email: str, guests) -> list[dict]:
    out = {g.email: {"name": g.name.strip(), "email": g.email} for g in guests if g.email != client_email}
    if len(out) > MOST_GUESTS:
        raise Problem(f"A meeting can have up to {MOST_GUESTS} more people.", field="guests")
    return list(out.values())


def _check_can_email(s, a: Appointment, emails: list[str] | None = None) -> None:
    blocked = sender.blocked_emails(s, a.business_id, emails or people(a))
    for email, why in blocked.items():
        raise Problem(f"{email} " + ("opted out of your emails." if why == "opt_out" else "bounced before."), 409)


def _last_account(s, a: Appointment, c: Calendar) -> UUID | None:
    return s.scalar(select(Send.smtp_account_id).where(Send.appointment_id == a.id).order_by(Send.created_at.desc()).limit(1)) or c.smtp_account_id


def _notify(s, a: Appointment, c: Calendar, kinds: list[str], to: list[str] | None = None) -> None:
    """Tell the people in the meeting if we can. The change to the calendar stands either way. Someone who opted out
    does not keep the others from being told."""
    a.email_problem = ""
    account_id = _last_account(s, a, c)
    blocked = sender.blocked_emails(s, a.business_id, to or people(a))
    for email in to or people(a):
        try:
            with s.begin_nested():
                if email in blocked:
                    raise Problem(f"{email} " + ("opted out of your emails." if blocked[email] == "opt_out" else "bounced before."))
                _emails(s, a, sender.usable_account(s, account_id), kinds, [email])
        except Problem as e:
            a.email_problem = a.email_problem or e.message


def confirm_again(s, a: Appointment, c: Calendar) -> None:
    """The same confirmation once more, for example after it bounced."""
    if a.status in ("cancelled", "pending") or a.starts_at <= now() or a.taken_down_at:
        raise Problem("This appointment is over, cancelled, taken down or not accepted yet.", 409)
    if s.scalar(select(Send.id).where(Send.appointment_id == a.id, Send.kind != "reminder", Send.status.in_(["queued", "sending", "unknown"])).limit(1)):
        raise Problem("An email about this appointment is still waiting or unclear.", 409)
    _check_can_email(s, a, [a.client_email])
    _emails(s, a, sender.usable_account(s, _last_account(s, a, c)), ["booking"], [a.client_email])
    a.email_problem = ""


def _stop_waiting(s, a: Appointment, why: str, email: str | None = None) -> None:
    q = select(Send).where(Send.appointment_id == a.id, Send.status == "queued")
    for x in s.scalars((q.where(Send.to_email == email) if email else q).with_for_update()):
        sender.finish(s, x, "cancelled", response=why)


def cancel(s, a: Appointment, c: Calendar, by_client: bool, message: str = "") -> None:
    """The business must be locked. For a booking that waits for an answer, this is the no."""
    if a.status == "cancelled":
        return
    if a.starts_at <= now():
        raise Problem("This appointment has already started.", 409)
    waited = a.status == "pending"
    a.status, a.requested_start, a.message = "cancelled", None, message.strip()
    a.sequence += 1
    outside.touch(s, a)
    _stop_waiting(s, a, "The appointment was cancelled")
    if by_client:
        activity.record(s, "visitor", "Appointment cancelled by client", "", a.business_id)
        if a.guests:
            _notify(s, a, c, ["cancel"], [g["email"] for g in a.guests])
    else:
        _notify(s, a, c, ["declined" if waited else "cancel"])


def accept(s, a: Appointment, c: Calendar) -> None:
    """Say yes to a booking that waits for an answer. The business must be locked."""
    if a.status != "pending":
        raise Problem("There is no booking to accept.", 409)
    if a.starts_at <= now():
        raise Problem("This time has passed.", 409)
    a.status = "booked"
    outside.touch(s, a)
    _notify(s, a, c, ["booking", "reminder"])


def move(s, a: Appointment, c: Calendar, start: datetime, message: str = "") -> None:
    """The business must be locked."""
    if a.status == "cancelled":
        raise Problem("This appointment was cancelled.", 409)
    if start <= now():
        raise Problem("Choose a time in the future.")
    length = a.ends_at - a.starts_at
    # A new time from the business is also a yes.
    a.starts_at, a.ends_at, a.requested_start, a.status, a.message = start, start + length, None, "booked", message.strip()
    a.sequence += 1
    _save(s, "Another appointment is already at that time.")
    outside.touch(s, a)
    _notify(s, a, c, ["change", "reminder"])


def change_way(s, a: Appointment, c: Calendar, way: Way, message: str = "") -> None:
    """Another place, number or link, for this appointment only. The business must be locked."""
    if a.status == "cancelled" or a.starts_at <= now():
        raise Problem("This appointment is over or cancelled.", 409)
    new = way.tidy()
    if new.get("make"):
        outside_ready(s, a.business_id, [new])
        if new["make"] == a.way.get("make"):
            new["link"] = a.way.get("link", "")
    if new["kind"] == "phone" and new["caller"] == "us" and not a.client_phone:
        raise Problem("The client gave no phone number.", 409)
    if new["kind"] == "client_place":
        if not way.address.strip():
            raise Problem("An address is needed for the visit.", field="address")
        new["address"] = way.address.strip()
    if new == a.way or new["kind"] == "video" == a.way["kind"] and new.get("link") and new["link"] == a.way.get("link"):
        return
    a.way, a.message = new, message.strip()
    a.sequence += 1
    outside.touch(s, a)
    if a.status != "pending":
        _notify(s, a, c, ["change"])


def link_ready(s, a: Appointment) -> bool:
    """The video link came. Emails that wait for it may leave. Whoever already got one without it gets the link now.
    The business must be locked."""
    waits = select(Send.to_email).where(Send.appointment_id == a.id, Send.status == "queued", Send.kind.in_(["booking", "change"]))
    told = [e for e in people(a) if e not in set(s.scalars(waits))]
    outside.release(s, a)
    if told and s.scalar(select(Send.id).where(Send.appointment_id == a.id, Send.kind.in_(["booking", "change"]), Send.status.in_(["sending", "accepted", "unknown"])).limit(1)):
        a.sequence += 1
        a.message = ""
        _notify(s, a, s.get_one(Calendar, a.business_id), ["change"], told)
    return True


def outside_ready(s, business_id: UUID, ways: list[dict]) -> None:
    for w in ways:
        if w.get("make") and not s.get(Connection, (business_id, w["make"])):
            raise Problem(f"Connect {outside.PROVIDERS[w['make']].name} first, under Calendar and video.", field="ways")


def set_guests(s, a: Appointment, c: Calendar, guests: list[Guest]) -> None:
    """New people get the confirmation, and people taken off the list are told. The business must be locked."""
    if a.status == "cancelled" or a.starts_at <= now():
        raise Problem("This appointment is over or cancelled.", 409)
    before = {g["email"] for g in a.guests}
    new = _guests(a.client_email, guests)
    after = {g["email"] for g in new}
    added, gone = [g["email"] for g in new if g["email"] not in before], sorted(before - after)
    if added:
        _check_can_email(s, a, added)
    a.guests = new
    for email in gone:
        _stop_waiting(s, a, "This person was taken off the appointment", email)
    if a.status == "pending":
        return  # they hear about it when the business says yes
    if gone:
        _notify(s, a, c, ["cancel"], gone)
    if added:
        _notify(s, a, c, ["booking", "reminder"], added)


def can_change(a: Appointment, x: Service) -> bool:
    """Clients can change or cancel until the business's own limit."""
    return now() < a.starts_at - timedelta(minutes=x.change_minutes)


def decide(s, a: Appointment, c: Calendar, accept: bool) -> None:
    """Answer a client's request for a new time. The business must be locked."""
    if not a.requested_start or a.status == "cancelled":
        raise Problem("There is no request to answer.", 409)
    if accept:
        move(s, a, c, a.requested_start)
    else:
        a.requested_start = None
        _notify(s, a, c, ["kept"], [a.client_email])


def news(biz: Business, c: Calendar, a: Appointment, what: str) -> tuple[str, str, str] | None:
    """A short email from Clivoy to the business about what a client did. Not counted, and without anything that the
    client typed: that is in the app."""
    if not c.notify:
        return None
    from .messages import nice_time
    return (biz.email, f"{what}: {a.service_name}",
            f"{what}.\n\n{a.service_name}\n{nice_time(a.starts_at, biz.timezone)}\n\n"
            f"See the client and the details:\n{settings().public_url}/app/appointments/{a.id}\n\n"
            f"You can turn these emails off in Booking settings.\n")


# --- CSV ----------------------------------------------------------------------------------

FIELDS = {
    "client_name": ("Client name", True, ("client name", "client", "customer", "customer name", "name")),
    "client_email": ("Client email", True, ("client email", "email", "customer email", "email address", "e-mail")),
    "client_phone": ("Phone", False, ("phone", "mobile", "client phone", "phone number")),
    "service": ("Meeting type", True, ("service", "meeting type", "appointment", "type", "treatment")),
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
    biz = s.get_one(Business, c.business_id)
    taken, out = [], []
    for n, row in enumerate(invoicing.mapped_rows(content, mapping, FIELDS), start=2):
        v = {f: row.get(mapping.get(f) or "", "").strip() for f in FIELDS}
        errors = [f"{FIELDS[f][0]} is empty." for f in FIELDS if FIELDS[f][1] and not v[f]]
        warnings, start, service, day = [], None, services.get(v["service"].lower()), None
        if v["service"] and not service:
            errors.append(f"There is no meeting type called “{v['service']}”.")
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
        if service and not errors:
            try:
                _way(biz, service, service.ways[0]["kind"], v["client_phone"], "")
            except Problem as e:
                errors.append(e.message)
        if start and start <= now():
            errors.append("The time is in the past.")
        elif start and service and not errors:
            end = start + timedelta(minutes=service.minutes)
            if any(x < end and y > start for x, y, *_ in _busy(s, c.business_id, start, end)):
                errors.append("Clashes with an appointment in your calendar.")
            if outside.busy(s, c.business_id, start, end):
                warnings.append("Your connected calendar is busy then.")
            other = next((r for a, b, r in taken if a < end and b > start), None)
            if other:
                errors.append(f"Clashes with row {other} in this file.")
            hours = _special(s, c, day, day).get(day, (service.hours or c.hours)[day.weekday()])
            if not hours and day in _special(s, c, day, day):
                warnings.append("You blocked this date.")
            elif not any(a <= start and end <= b for a, b in _windows(c, hours, day)):
                warnings.append("Outside your working hours.")
            if not errors:
                taken.append((start, end, n))
        out.append({"row": n, "errors": errors, "warnings": warnings, "values": v, "start": start, "service": service})
    return out


# --- Settings -----------------------------------------------------------------------------

Hours = list[tuple[str, str]]


def _hours(day: Hours) -> Hours:
    last = time(0)
    try:
        for a, b in day:
            a, b = time.fromisoformat(a), time.fromisoformat(b)
            if a >= b or a < last:
                raise ValueError("Each opening time must be before its closing time, and times must not overlap")
            last = b
    except ValueError as e:
        raise ValueError(str(e) if "opening" in str(e) else "Enter times like 10:00")
    return day


DayHours = Annotated[Hours, Field(max_length=6), AfterValidator(_hours)]
Week = Annotated[list[DayHours], Field(min_length=7, max_length=7)]
plain_hours = lambda week: [[list(x) for x in day] for day in week]


class CalendarIn(BaseModel):
    """The hours and the online booking are saved on their own. What is left out stays as it is."""
    enabled: bool | None = None
    smtp_account_id: UUID | None = None
    hours: Week | None = None


def save_calendar(s, c: Calendar, d: CalendarIn) -> None:
    hours = c.hours if d.hours is None else plain_hours(d.hours)
    if (d.enabled or d.enabled is None and c.enabled) and not any(hours):
        raise Problem("Add working hours first." if d.enabled else "Clients can book online, so keep at least one day open, or close online booking first.",
                      field="hours")
    if d.enabled is not None:
        if d.enabled or d.smtp_account_id:
            sender.usable_account(s, d.smtp_account_id)
        if d.enabled and not s.scalar(select(Service.id).where(Service.business_id == c.business_id, Service.active).limit(1)):
            raise Problem("Add a meeting type first.")
        if d.enabled and not (live().captcha_ready and "booking" not in s.get_one(Business, c.business_id).features_off):
            raise Problem("Online booking is not switched on yet. Contact us.", 409)
        c.enabled, c.smtp_account_id = d.enabled, d.smtp_account_id
    c.hours = hours




Slug = Annotated[str, Field(pattern=r"^[a-z0-9](-?[a-z0-9])+$", max_length=60)]


class PageIn(BaseModel):
    """The look and the address of the booking page."""
    title: str = Field(default="", max_length=100)
    intro: str = Field(default="", max_length=1000)
    color: Color = ""
    slug: Slug
    notify: bool = True


class ServiceIn(BaseModel):
    """A meeting type. What is left out of a change stays as it is."""
    name: str = Field(min_length=1, max_length=100)
    minutes: int = Field(ge=5, le=720)
    active: bool = True
    slug: Slug | None = None
    description: str = Field(default="", max_length=1000)
    ways: list[Way] = Field(default=[Way(kind="in_person")], min_length=1, max_length=4)
    price: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)] | None = None
    show_payment: bool = False
    listed: bool = True
    hours: Week | None = None
    step_minutes: int | None = Field(default=None, ge=5, le=240)
    notice_minutes: int | None = Field(default=None, ge=0, le=43200)
    days_ahead: int | None = Field(default=None, ge=1, le=365)
    per_day: int | None = Field(default=None, ge=1, le=100)
    gap_minutes: int = Field(default=0, ge=0, le=240)
    needs_approval: bool = False
    client_moves: bool = False
    change_minutes: int = Field(default=0, ge=0, le=20160)
    questions: Questions = []
    reminders: Reminders = [1440]
    after_url: Link = ""

    @model_validator(mode="after")
    def check(self):
        if len({w.kind for w in self.ways}) < len(self.ways):
            raise ValueError("Choose each way to meet once")
        if self.hours is not None and not any(self.hours):
            raise ValueError("Add hours on at least one day")
        return self


def fill_service(s, x: Service, d: ServiceIn) -> None:
    """Appointments that are already booked keep their name, length and place. The business must be locked."""
    given = d.model_dump(include=d.model_fields_set - {"name", "slug", "ways", "hours"})
    for k, v in given.items():
        setattr(x, k, v.strip() if isinstance(v, str) else v)
    name = " ".join(d.name.split())
    if x.active is not False:
        same = s.scalar(select(Service.id).where(func.lower(Service.name) == name.lower(), Service.active, Service.id != x.id))
        if same:
            raise Problem("You already have a meeting type with this name.", field="name")
        x.name = name
    if "ways" in d.model_fields_set:
        ways = [w.tidy() for w in d.ways]
        outside_ready(s, x.business_id, ways)
        x.ways = ways
    if "hours" in d.model_fields_set:
        x.hours = plain_hours(d.hours) if d.hours else None
    taken = lambda slug: s.scalar(select(Service.id).where(Service.slug == slug, Service.id != x.id))
    if d.slug:
        if taken(d.slug):
            raise Problem("Another meeting type has this link.", field="slug")
        x.slug = d.slug
    elif not x.slug:
        x.slug = slugify(name, "meeting")
        if taken(x.slug):
            x.slug += f"-{secrets.token_hex(3)}"
