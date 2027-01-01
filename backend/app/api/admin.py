from datetime import date
from decimal import Decimal
from smtplib import SMTPException
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .. import activity, announce, invoicing, ledger, pace, prices, scheduling, sender, services, sysmail
from ..config import plans, settings
from ..errors import Problem
from ..invoicing import Email
from ..models import (AbuseReport, Activity, Announcement, AnnouncementSend, Application, AuthToken, Batch, Business, Calendar, CompanyDetails, Connection,
                      Control, LoginSession, Payment, PriceSettings, Send, Service, SmtpAccount, Subscription, User)
from ..sender import sent_today
from ..timeutil import day_start, now, today
from .auth import send_password_link
from .business import _smtp_row
from .common import FEATURES, AdminDb, AdminId, find, open_login, page, rate_limit, usage_of
from .public import PAGES

router = APIRouter(prefix="/admin")


@router.get("/dashboard")
def dashboard(s: AdminDb):
    c = services.live()
    count = lambda model, *where: s.scalar(select(func.count()).select_from(model).where(*where))
    return {
        "stop_all": s.get_one(Control, 1).stop_all,
        "new_applications": count(Application, Application.status == "new"),
        "customers": count(Business, Business.status == "active"),
        "open_reports": count(AbuseReport, AbuseReport.status == "open"),
        "accepted_today": count(Send, Send.status == "accepted", Send.finished_at >= day_start()),
        "waiting": count(Send, Send.status == "queued"),
        "unknown": count(Send, Send.status == "unknown"),
        "paused_announcements": count(Announcement, Announcement.paused_reason != ""),
        "paused_batches": count(Batch, Batch.paused_reason != ""),
        "failed_accounts": count(SmtpAccount, SmtpAccount.status == "failed", SmtpAccount.deleted_at.is_(None)),
        "check_inbox_ready": c.check_inbox_ready or not c.sender_checks,
        "booking_ready": c.captcha_ready, "mail_problem": services.overview()["mail_problem"],
        "failed_checks": count(SmtpAccount, SmtpAccount.check_problem.not_in(["", "no inbox"]), SmtpAccount.deleted_at.is_(None)),
    }


class Switch(BaseModel):
    on: bool


@router.post("/stop-all")
def stop_all(data: Switch, s: AdminDb):
    # Waits for any claim in progress; every later claim sees the new value.
    s.scalars(select(Control).with_for_update()).one().stop_all = data.on
    activity.record(s, "admin", "All sending stopped" if data.on else "Sending allowed again")
    s.commit()
    return {"stop_all": data.on}


# --- Clivoy's own services, and emails from the admin ----------------------------------------

Group = Literal["email", "booking", "inbox", "google", "microsoft", "zoom"]
Host = Annotated[str, Field(min_length=3, max_length=253, pattern=r"^[A-Za-z0-9.-]+$")]
Port = Annotated[int, Field(ge=1, le=65535)]
Secret = Annotated[str, Field(default="", max_length=500)]  # empty keeps the saved one


class Trimmed(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class EmailService(Trimmed):
    system_smtp_host: Host
    system_smtp_port: Port
    system_smtp_security: Literal["ssl", "starttls", "none"]
    system_smtp_username: str = Field(default="", max_length=320)
    system_smtp_password: Secret
    system_from_email: Email
    admin_notify_email: Email


class BookingService(Trimmed):
    turnstile_site_key: str = Field(min_length=10, max_length=100, pattern=r"^[\w-]+$")
    turnstile_secret_key: Secret


class InboxService(Trimmed):
    check_inbox_email: Email
    check_inbox_password: Secret
    check_inbox_imap_host: Host
    check_inbox_imap_port: Port
    check_inbox_username: str = Field(default="", max_length=320)
    check_inbox_auth_server: Host


ClientId = Annotated[str, Field(min_length=5, max_length=200, pattern=r"^[\w.-]+$")]


class GoogleService(Trimmed):
    google_client_id: ClientId
    google_client_secret: Secret


class MicrosoftService(Trimmed):
    microsoft_client_id: ClientId
    microsoft_client_secret: Secret


class ZoomService(Trimmed):
    zoom_client_id: ClientId
    zoom_client_secret: Secret


@router.get("/services")
def get_services(_: AdminId):
    return services.overview()


def _save_service(s, group: str, data: BaseModel) -> dict:
    services.save(s, group, data.model_dump())
    activity.record(s, "admin", "Set-up changed", group)
    s.commit()
    return services.overview()


@router.put("/services/email")
def save_email_service(data: EmailService, s: AdminDb):
    return _save_service(s, "email", data)


@router.put("/services/booking")
def save_booking_service(data: BookingService, s: AdminDb):
    return _save_service(s, "booking", data)


@router.put("/services/inbox")
def save_inbox_service(data: InboxService, s: AdminDb):
    return _save_service(s, "inbox", data)


@router.put("/services/google")
def save_google(data: GoogleService, s: AdminDb):
    return _save_service(s, "google", data)


@router.put("/services/microsoft")
def save_microsoft(data: MicrosoftService, s: AdminDb):
    return _save_service(s, "microsoft", data)


@router.put("/services/zoom")
def save_zoom(data: ZoomService, s: AdminDb):
    return _save_service(s, "zoom", data)


@router.delete("/services/{group}")
def forget_service(group: Group, s: AdminDb):
    services.forget(s, group)
    activity.record(s, "admin", "Set-up changed", f"{group}: the .env file is used again")
    s.commit()
    return services.overview()


class Letter(Trimmed):
    to: Email
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)


@router.post("/email")
def write_email(data: Letter, s: AdminDb, admin_id: AdminId):
    """One email from Clivoy's own address. It is sent now, so the admin sees the server's answer."""
    rate_limit("write-email", str(admin_id), 60, 3600)
    try:
        services.send_own(data.to, data.subject, data.message + "\n")
    except (OSError, SMTPException) as e:
        raise Problem(f"The email was not sent. {sysmail.explain(e, services.live().system_smtp_host)}", 502)
    activity.record(s, "admin", "Email sent", f"{data.to}: {data.subject}", s.scalar(select(User.business_id).where(User.email == data.to)))
    s.commit()
    return {"ok": True}


# --- One email to all customers --------------------------------------------------------------

class AnnouncementIn(Trimmed):
    id: UUID  # made by the browser, so that a second click does not send it twice
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)
    news: bool


def _counts(s, ids: list[UUID]) -> dict[UUID, dict]:
    """For each one: accepted, waiting, failed, unknown, left_out."""
    words = {"queued": "waiting", "sending": "waiting", "skipped": "left_out", "cancelled": "left_out"}
    result = {id: dict.fromkeys(("accepted", "waiting", "failed", "unknown", "left_out"), 0) for id in ids}
    for id, status, n in s.execute(select(AnnouncementSend.announcement_id, AnnouncementSend.status, func.count())
                                   .where(AnnouncementSend.announcement_id.in_(ids)).group_by(AnnouncementSend.announcement_id, AnnouncementSend.status)):
        result[id][words.get(status, status)] += n
    return result


def _announcement(a: Announcement, counts: dict) -> dict:
    return {"id": a.id, "subject": a.subject, "message": a.message, "news": a.news, "paused": a.paused_reason, "at": a.created_at, "counts": counts}


@router.get("/announcements")
def announcements(s: AdminDb, p: int = 1):
    rows, more = page(s, select(Announcement).order_by(Announcement.created_at.desc()), p)
    counts = _counts(s, [a.id for a, in rows])
    return {"rows": [_announcement(a, counts[a.id]) for a, in rows], "more": more,
            "customers": announce.size(s, False), "news_readers": announce.size(s, True)}


@router.post("/announcements")
def announce_to_all(data: AnnouncementIn, s: AdminDb, admin_id: AdminId):
    """It goes out one by one in the background. See announce.py."""
    rate_limit("announce", str(admin_id), 10, 3600)
    if s.scalar(insert(Announcement).values(**data.model_dump()).on_conflict_do_nothing().returning(Announcement.id)):
        people = s.execute(announce.audience(data.news).order_by(User.created_at)).all()
        if not people:
            raise Problem("There is no active customer to send this to.", 409)
        s.execute(insert(AnnouncementSend), [{"announcement_id": data.id, "user_id": id, "to_email": email} for id, email in people])
        activity.record(s, "admin", "Email to all customers", f"{len(people)}: {data.subject}")
        s.commit()
    return {"id": data.id}


@router.get("/announcements/{id}")
def announcement(id: UUID, s: AdminDb):
    a = find(s, Announcement, id)
    rows = s.execute(select(AnnouncementSend, Business.id, Business.name).join(User, User.id == AnnouncementSend.user_id)
                     .join(Business, Business.id == User.business_id).where(AnnouncementSend.announcement_id == id).order_by(Business.name)).all()
    return _announcement(a, _counts(s, [id])[id]) | {"sends": [
        {"id": x.id, "to": x.to_email, "status": x.status, "detail": x.detail, "at": x.at, "business_id": b, "business": name} for x, b, name in rows]}


class Next(BaseModel):
    do: Literal["continue", "retry", "stop"]


@router.post("/announcements/{id}/next")
def change_announcement(id: UUID, data: Next, s: AdminDb):
    """Go on after a pause, try the refused ones again, or stop the ones that still wait."""
    a = find(s, Announcement, id)
    a.paused_reason = ""
    if data.do != "continue":
        old, new = ("failed", "queued") if data.do == "retry" else ("queued", "cancelled")
        s.execute(update(AnnouncementSend).where(AnnouncementSend.announcement_id == id, AnnouncementSend.status == old).values(status=new, detail=""))
    words = {"continue": "continued", "retry": "tried again", "stop": "stopped"}[data.do]
    activity.record(s, "admin", f"Email to all customers {words}", a.subject)
    s.commit()
    return {"ok": True}


# --- Prices -------------------------------------------------------------------------------

Price = Annotated[Decimal, Field(ge=0, le=100_000, decimal_places=2)]
Emails = Annotated[int, Field(ge=1, le=1_000_000)]


class PlanPrice(BaseModel):
    monthly_price: Price
    monthly_emails: Emails


class ExtraPrice(BaseModel):
    price: Price
    emails: Emails


class PricesIn(BaseModel):
    plans: dict[str, PlanPrice]
    extra: ExtraPrice
    smtp_setup_price: Price
    yearly_months_charged: int = Field(ge=1, le=12)


@router.get("/prices")
def get_prices(s: AdminDb):
    row, now_ = s.get(PriceSettings, 1), prices.current(s)
    return {k: now_[k] for k in ("plans", "extra", "smtp_setup_price", "yearly_months_charged")} | {"changed": bool(row and row.changes)}


def _save_prices(s, changes: dict, detail: str) -> dict:
    s.merge(PriceSettings(id=1, changes=changes))
    activity.record(s, "admin", "Prices changed", detail)
    s.commit()
    return get_prices(s)


@router.put("/prices")
def save_prices(data: PricesIn, s: AdminDb):
    """For payments from now on. Running plans keep the emails they were sold with."""
    names = {p["code"]: p["name"] for p in plans()["plans"]}
    if set(data.plans) != set(names):
        raise Problem("The plans changed. Open this page again.", 409)
    money = lambda v: f"{v:.2f}"
    values = {"plans": {code: {"monthly_price": money(p.monthly_price), "monthly_emails": p.monthly_emails} for code, p in data.plans.items()},
              "extra": {"price": money(data.extra.price), "emails": data.extra.emails},
              "smtp_setup_price": money(data.smtp_setup_price), "yearly_months_charged": data.yearly_months_charged}
    words = [f"{names[c]} {p['monthly_price']} for {p['monthly_emails']}" for c, p in values["plans"].items()]
    words += [f"extra {values['extra']['price']} for {data.extra.emails}", f"set-up {values['smtp_setup_price']}", f"yearly {data.yearly_months_charged} months"]
    return _save_prices(s, values, ", ".join(words))


@router.delete("/prices")
def forget_prices(s: AdminDb):
    return _save_prices(s, {}, "The first prices are used again")


# --- Company details ----------------------------------------------------------------------

class CompanyIn(BaseModel):
    """Only what differs from frontend/company.json. A detail that is left out follows the file again."""
    legal_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: Email | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^$|^\+?[\d\s()./-]{6,}$")
    address: str | None = Field(default=None, max_length=500)
    law: str | None = Field(default=None, max_length=100)
    courts: str | None = Field(default=None, max_length=100)
    refund_days: str | None = Field(default=None, pattern=r"^$|^[1-9]\d{0,2}$")
    deletion_days: str | None = Field(default=None, pattern=r"^$|^[1-9]\d{0,2}$")
    policies_updated: date | None = None

    @field_validator("legal_name", "phone", "address", "law", "courts", "refund_days", "deletion_days", mode="before")
    @classmethod
    def trim(cls, v):
        return v.strip() if isinstance(v, str) else v


@router.get("/company")
def company(s: AdminDb):
    saved = s.get(CompanyDetails, 1)
    return {"details": saved.details if saved else {}}


@router.put("/company")
def save_company(data: CompanyIn, s: AdminDb):
    s.merge(CompanyDetails(id=1, details=data.model_dump(mode="json", exclude_none=True)))
    activity.record(s, "admin", "Company details changed")
    s.commit()
    return company(s)


# --- Applications -------------------------------------------------------------------------

def _application(a: Application) -> dict:
    return {c.key: getattr(a, c.key) for c in Application.__table__.columns}


@router.get("/applications")
def applications(s: AdminDb, status: str = "", p: int = 1):
    query = select(Application).order_by(Application.created_at.desc())
    if status:
        query = query.where(Application.status == status)
    rows, more = page(s, query, p)
    return {"rows": [_application(a) for a, in rows], "more": more}


@router.get("/applications/{id}")
def application(id: UUID, s: AdminDb):
    return _application(find(s, Application, id))


class ApplicationUpdate(BaseModel):
    status: Literal["new", "contacted", "rejected"]
    notes: str = Field(default="", max_length=3000)


@router.put("/applications/{id}")
def update_application(id: UUID, data: ApplicationUpdate, s: AdminDb):
    a = find(s, Application, id)
    if a.status != "approved":
        a.status = data.status
    a.notes = data.notes
    activity.record(s, "admin", f"Application marked {a.status}", a.business_name)
    s.commit()
    return {"ok": True}


# --- Payments -----------------------------------------------------------------------------

class PaymentIn(BaseModel):
    kind: Literal["plan", "extra", "smtp_setup"]
    plan_code: str = ""
    interval: Literal["monthly", "yearly", ""] = ""
    start: Literal["now", "after"] = "after"
    packs: int = Field(default=1, ge=1, le=100)
    amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    paid_on: date
    method: str = Field(min_length=1, max_length=60)
    reference: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)


def _record_payment(s, business_id: UUID, d: PaymentIn) -> Payment:
    """The business must be locked."""
    if d.paid_on > today():
        raise Problem("The payment date is in the future.", field="paid_on")
    chosen = prices.plan(s, d.plan_code) if d.kind == "plan" else None
    if d.kind == "plan" and (not chosen or not d.interval):
        raise Problem("Choose a plan, and monthly or yearly.", field="plan_code")
    pay = Payment(id=uuid4(), business_id=business_id, kind=d.kind, plan_code=chosen["code"] if chosen else "",
                  interval=d.interval if chosen else "", amount=d.amount, paid_on=d.paid_on, method=d.method.strip(),
                  reference=d.reference.strip(), note=d.note.strip())
    s.add(pay)
    s.flush()
    if chosen:
        ledger.add_plan(s, pay, chosen, d.start == "now")
    elif d.kind == "extra":
        ledger.add_extra(s, pay, prices.current(s)["extra"]["emails"] * d.packs)
    activity.record(s, "admin", "Payment recorded", f"{d.kind} {plans()["currency"]} {d.amount} {d.method}", business_id)
    return pay


class PaymentRequest(PaymentIn):
    key: str = Field(min_length=8, max_length=80)


@router.post("/customers/{id}/payments")
def add_payment(id: UUID, data: PaymentRequest, s: AdminDb):
    _customer(s, id)
    result = invoicing.once(s, id, f"pay:{data.key}"[:80], lambda: {"id": str(_record_payment(s, id, data).id)})
    s.commit()
    return result


def _payment_row(x: Payment, name: str, gone: bool = False) -> dict:
    return {"id": x.id, "business_id": x.business_id, "business": name, "kind": x.kind, "plan": x.plan_code,
            "interval": x.interval, "amount": x.amount, "paid_on": x.paid_on, "method": x.method,
            "reference": x.reference, "note": x.note, "undone_at": x.undone_at, "deleted": gone}


@router.post("/payments/{id}/undo")
def undo_payment(id: UUID, s: AdminDb):
    """For a payment that was recorded by mistake. The row stays, marked as undone."""
    business_id = find(s, Payment, id).business_id
    _customer(s, business_id)
    ledger.lock_business(s, business_id)
    pay = s.scalars(select(Payment).where(Payment.id == id).execution_options(populate_existing=True)).one()
    if pay.undone_at:
        raise Problem("This payment was already undone.", 409)
    ledger.undo_payment(s, pay)
    activity.record(s, "admin", "Payment undone", f"{pay.kind} {plans()["currency"]} {pay.amount} {pay.method}", business_id)
    s.commit()
    return {"ok": True}


@router.get("/payments")
def payments(s: AdminDb, p: int = 1):
    rows, more = page(s, select(Payment, Business.name, Business.status == "deleted").join(Business, Business.id == Payment.business_id)
                      .order_by(Payment.created_at.desc()), p)
    return {"rows": [_payment_row(*r) for r in rows], "more": more}


# --- Customers ----------------------------------------------------------------------------

def _customer(s, id: UUID) -> Business:
    """A customer who was not deleted."""
    b = find(s, Business, id)
    if b.status == "deleted":
        raise Problem("This customer was deleted.", 404)
    return b


class CustomerIn(BaseModel):
    application_id: UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(default="", max_length=200)
    email: Email
    phone: str = Field(default="", max_length=30)
    address: str = Field(default="", max_length=600)
    payment: PaymentIn


@router.post("/customers")
def create_customer(data: CustomerIn, s: AdminDb):
    if s.scalar(select(User.id).where(User.email == data.email)):
        raise Problem("A customer with this email already exists.", 409, "email")
    if data.payment.kind != "plan":
        raise Problem("A new customer needs a plan payment.", field="plan_code")
    application = None
    if data.application_id:
        application = s.scalar(select(Application).where(Application.id == data.application_id).with_for_update())
        if not application or application.business_id:
            raise Problem("This application was already used.", 409)
    biz = Business(id=uuid4(), name=data.name.strip(), contact_name=data.contact_name.strip(), email=data.email,
                   phone=data.phone.strip(), address=data.address.strip(),
                   daily_limit=None)
    s.add(biz)
    s.flush()
    user = User(business_id=biz.id, email=data.email)
    s.add(user)
    if application:
        application.status, application.business_id = "approved", biz.id
    _record_payment(s, biz.id, data.payment)
    activity.record(s, "admin", "Customer created", biz.name, biz.id)
    s.flush()
    send_password_link(s, user, first=True)
    return {"id": biz.id}


@router.get("/customers")
def customers(s: AdminDb, q: str = "", p: int = 1):
    query = (select(Business, User.password_hash.is_not(None), Subscription.plan_name, Subscription.ends_at)
             .join(User, User.business_id == Business.id)
             .outerjoin(Subscription, (Subscription.business_id == Business.id)
                        & (Subscription.starts_at <= now()) & (Subscription.ends_at > now()))
             .order_by(Business.created_at.desc()))
    if q.strip():
        query = query.where(or_(Business.name.icontains(q.strip(), autoescape=True),
                                Business.email.icontains(q.strip(), autoescape=True),
                                User.email.icontains(q.strip(), autoescape=True)))
    rows, more = page(s, query, p)
    daily = pace.business_limits(s, [r[0] for r in rows])
    return {"rows": [{"id": b.id, "name": b.name, "email": b.email, "status": b.status, "daily_limit": daily[b.id],
                      "signed_up": ready, "plan": name, "plan_ends_at": ends, "created_at": b.created_at}
                     for b, ready, name, ends in rows], "more": more}


def _booking(s, b: Business) -> dict:
    """Whether clients can book online, and what is missing if they cannot."""
    c = s.get(Calendar, b.id)
    services_ready = s.scalar(select(Service.id).where(Service.business_id == b.id, Service.active).limit(1)) is not None
    missing = [what for what, wrong in (
        ("keys", not services.live().captcha_ready), ("off", "appointments" in b.features_off), ("booking_off", "booking" in b.features_off), ("suspended", b.status != "active"),
        ("taken_down", bool(c and c.taken_down_at)), ("service", not services_ready), ("customer", not (c and c.enabled))) if wrong]
    return {"open": not missing, "missing": missing, "url": scheduling.page_url(c) if c and not missing else None}


@router.get("/customers/{id}")
def customer(id: UUID, s: AdminDb):
    b = _customer(s, id)
    usage = usage_of(s, id)
    user = s.scalars(select(User).where(User.business_id == id)).one()
    accounts = s.scalars(select(SmtpAccount).where(SmtpAccount.business_id == id, SmtpAccount.deleted_at.is_(None))).all()
    pays = s.scalars(select(Payment).where(Payment.business_id == id).order_by(Payment.created_at.desc())).all()
    upcoming = s.scalars(select(Subscription).where(Subscription.business_id == id, Subscription.starts_at > now())).all()
    return {
        "id": b.id, "name": b.name, "contact_name": b.contact_name, "email": b.email, "phone": b.phone,
        "address": b.address, "status": b.status, "daily_limit": pace.business_limit(s, b), "fixed_limit": b.daily_limit, "login_email": user.email,
        "signed_up": user.password_hash is not None, "created_at": b.created_at, "usage": usage,
        "sent_today": sent_today(s, Send.business_id, id),
        "needed_per_day": -(-usage["plan_granted"] // 30) if usage["plan_granted"] else 0,
        "upcoming": [{"plan": x.plan_name, "starts_at": x.starts_at} for x in upcoming],
        "accounts": [_smtp_row(s, a) for a in accounts],
        "features": {f: f not in b.features_off for f in FEATURES}, "booking": _booking(s, b),
        "payments": [_payment_row(x, b.name) for x in pays]}


class CustomerUpdate(BaseModel):
    daily_limit: int | None = Field(default=None, ge=0, le=100_000)
    status: Literal["active", "suspended"] | None = None
    features: dict[Literal[tuple(FEATURES)], bool] = {}


@router.put("/customers/{id}")
def update_customer(id: UUID, data: CustomerUpdate, s: AdminDb):
    _customer(s, id)
    b = ledger.lock_business(s, id)
    if "daily_limit" in data.model_fields_set and data.daily_limit != b.daily_limit:  # null means automatic
        words = ["automatic" if n is None else str(n) for n in (b.daily_limit, data.daily_limit)]
        activity.record(s, "admin", "Daily limit changed", " to ".join(words), id)
        b.daily_limit = data.daily_limit
    for name, on in data.features.items():
        if on == (name in b.features_off):
            b.features_off = [f for f in FEATURES if (f in b.features_off if f != name else not on)]
            activity.record(s, "admin", "Feature turned on" if on else "Feature turned off", name, id)
    if data.status and data.status != b.status:
        activity.record(s, "admin", "Account suspended" if data.status == "suspended" else "Account active again", b.name, id)
        b.status = data.status
    s.commit()
    return {"ok": True}


class Contact(Trimmed):
    contact_name: str = Field(default="", max_length=200)
    login_email: Email


@router.put("/customers/{id}/contact")
def change_contact(id: UUID, data: Contact, s: AdminDb):
    """A new sign-in email ends open sign-ins and unused password links. The password stays the same."""
    _customer(s, id)
    b = ledger.lock_business(s, id)
    b.contact_name = data.contact_name
    user = s.scalars(select(User).where(User.business_id == id)).one()
    old = user.email
    if data.login_email != old:
        if s.scalar(select(User.id).where(User.email == data.login_email)):
            raise Problem("Another customer signs in with this email.", 409, "login_email")
        user.email = data.login_email
        if b.email == old:  # never changed by the customer, so it was only a copy
            b.email = data.login_email
        s.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
        s.execute(update(AuthToken).where(AuthToken.user_id == user.id, AuthToken.used_at.is_(None)).values(used_at=now()))
        activity.record(s, "admin", "Sign-in email changed", f"{old} to {data.login_email}", id)
    s.commit()
    return {"ok": True, "signed_up": user.password_hash is not None}


class DeleteCustomer(BaseModel):
    name: str  # typed by the admin, so that the wrong customer is not deleted by a slip


@router.post("/customers/{id}/delete")
def delete_customer(id: UUID, data: DeleteCustomer, s: AdminDb):
    """Deletes all their data for good. Only the name and the payments stay, for the accounts."""
    _customer(s, id)
    b = ledger.lock_business(s, id)
    if " ".join(data.name.split()).lower() != " ".join(b.name.split()).lower():
        raise Problem("The name is not the same. Nothing was deleted.", field="name")
    if s.scalar(select(Send.id).where(Send.business_id == id, Send.status == "sending").limit(1)):
        raise Problem("An email of this customer is going out right now. Try again in a minute.", 409)
    s.execute(delete(Connection).where(Connection.business_id == id))
    s.execute(select(func.erase_business(id)))
    activity.record(s, "admin", "Customer deleted", "All their data was deleted. The payments are kept.", id)
    s.commit()
    return {"ok": True}


@router.post("/customers/{id}/open")
def open_customer(id: UUID, response: Response, s: AdminDb, admin_id: AdminId):
    """The admin works in the customer's account, without their password. The log shows what the admin did."""
    user = s.scalar(select(User).where(User.business_id == id))
    if not user:
        raise Problem("Not found.", 404)
    open_login(response, s, user_id=user.id, admin_id=admin_id)
    activity.record(s, "admin", "Customer account opened", "", id)
    s.commit()
    return {"ok": True}


@router.post("/customers/{id}/password-link")
def password_link(id: UUID, s: AdminDb):
    user = s.scalar(select(User).where(User.business_id == id))
    if not user:
        raise Problem("Not found.", 404)
    activity.record(s, "admin", "Password link sent", "", id)
    send_password_link(s, user, first=user.password_hash is None)
    return {"ok": True}


# --- Sending health -----------------------------------------------------------------------

@router.get("/sending-health")
def sending_health(s: AdminDb):
    since = day_start()
    per_business = s.execute(
        select(Business,
               func.count().filter(Send.status == "accepted", Send.finished_at >= since),
               func.count().filter(Send.status == "queued"),
               func.count().filter(Send.status == "accepted"), func.count().filter(Send.status == "failed"),
               func.count().filter(Send.status == "unknown"), func.count().filter(Send.bounced_at.is_not(None)))
        .join(Send, Send.business_id == Business.id).group_by(Business.id).order_by(Business.name)).all()
    paused = s.execute(select(Batch, Business.name).join(Business, Business.id == Batch.business_id)
                       .where(Batch.paused_reason != "").order_by(Batch.created_at)).all()
    broken = s.execute(select(SmtpAccount, Business.name).join(Business, Business.id == SmtpAccount.business_id)
                       .where(SmtpAccount.deleted_at.is_(None), or_(SmtpAccount.status == "failed",
                              SmtpAccount.imap_status == "failed", SmtpAccount.paused_until > now()))).all()
    daily = pace.business_limits(s, [r[0] for r in per_business])
    names = ("today", "waiting", "accepted", "failed", "unknown", "bounced")
    return {"businesses": [{"id": b.id, "name": b.name, "daily_limit": daily[b.id], "status": b.status} | dict(zip(names, r))
                           for b, *r in per_business],
            "paused": [{"id": b.id, "business_id": b.business_id, "business": n, "size": b.size, "reason": b.paused_reason,
                        "at": b.created_at} for b, n in paused],
            "accounts": [{"id": a.id, "business_id": a.business_id, "business": n, "from_email": a.from_email,
                          "status": a.status, "detail": a.status_detail or a.imap_detail, "pause_reason": a.pause_reason,
                          "paused_until": a.paused_until} for a, n in broken]}


@router.post("/batches/{id}/resume")
def resume_batch(id: UUID, s: AdminDb):
    b = find(s, Batch, id)
    b.paused_reason, b.bounce_override = "", True
    activity.record(s, "admin", "Paused batch resumed", f"{b.size} emails", b.business_id)
    s.commit()
    return {"ok": True}


# --- Abuse reports and activity log -------------------------------------------------------

@router.get("/abuse")
def abuse(s: AdminDb, status: str = "open", p: int = 1):
    query = (select(AbuseReport, Business.name).outerjoin(Business, Business.id == AbuseReport.business_id)
             .order_by(AbuseReport.created_at.desc()))
    if status in ("open", "closed"):
        query = query.where(AbuseReport.status == status)
    rows, more = page(s, query, p)

    def down(r):
        target = s.get(PAGE_KINDS[r.target_kind], r.target_id) if r.target_id else None
        return target is not None and target.taken_down_at is not None
    return {"more": more, "rows": [{
        "id": r.id, "page_url": r.page_url, "reason": r.reason, "details": r.details, "reporter_email": r.reporter_email,
        "status": r.status, "at": r.created_at, "business_id": r.business_id, "business": n,
        "page_kind": r.target_kind, "taken_down": down(r),
        "take_down_url": f"/admin/pages/{r.target_kind}/{r.target_id}/take-down" if r.target_id else None} for r, n in rows]}


@router.post("/abuse/{id}/close")
def close_report(id: UUID, s: AdminDb):
    r = find(s, AbuseReport, id)
    r.status = "closed"
    activity.record(s, "admin", "Abuse report closed", r.reason, r.business_id)
    s.commit()
    return {"ok": True}


PAGE_KINDS = {kind: model for kind, model in PAGES.values()}


class TakeDown(BaseModel):
    down: bool


@router.post("/pages/{kind}/{id}/take-down")
def take_down(kind: str, id: UUID, data: TakeDown, s: AdminDb):
    """Closes the page and stops emails about it that are still waiting."""
    if kind not in PAGE_KINDS:
        raise Problem("Not found.", 404)
    target = find(s, PAGE_KINDS[kind], id)
    ledger.lock_business(s, target.business_id)
    target.taken_down_at = now() if data.down else None
    column = {"invoice": Send.invoice_id, "appointment": Send.appointment_id, "invitation": Send.invitation_id,
              "proposal": Send.proposal_version_id}.get(kind)
    if data.down and column is not None:
        for x in s.scalars(select(Send).where(column == id, Send.status == "queued").with_for_update()):
            sender.finish(s, x, "cancelled", response="The page was taken down")
    activity.record(s, "admin", "Page taken down" if data.down else "Page restored", kind, target.business_id)
    s.commit()
    return {"ok": True}


@router.get("/activity")
def activity_log(s: AdminDb, p: int = 1):
    rows, more = page(s, select(Activity, Business.name).outerjoin(Business, Business.id == Activity.business_id)
                      .order_by(Activity.id.desc()), p)
    return {"more": more, "rows": [{"id": a.id, "at": a.created_at, "actor": a.actor, "action": a.action,
                                    "detail": a.detail, "business_id": a.business_id, "business": n} for a, n in rows]}
