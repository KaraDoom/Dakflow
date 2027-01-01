import csv as csvlib
import imaplib
import io
import re
import secrets
import smtplib
from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Query, Response, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import object_session

from .. import activity, bulk, bounces, domaincheck, invoicing, ledger, pace, providers, sender, tax
from ..config import settings
from ..errors import Problem
from ..invoicing import Email, InvoiceIn
from ..models import (Appointment, Batch, Business, Calendar, Invitation, Mailing, Invoice, InvoiceFile, LedgerEntry, Payment, Proposal, ProposalVersion, Send, Service, SmtpAccount,
                      Suppression, TaxCounter)
from ..net import IMAP_PORTS, SMTP_PORTS
from ..render import invoice_url, make_file, pdf_name, tax_of, CURRENCIES
from ..security import encrypt
from ..tasks import send_account
from ..timeutil import HOME, now, read_zone, today, zones
from .common import BusinessId, TenantDb, find, page, rate_limit, start_task, usage_of

router = APIRouter()
NEVER_SENT = ("failed", "cancelled")
Key = Annotated[str, Field(min_length=8, max_length=80)]


# --- Dashboard, usage, settings -----------------------------------------------------------

@router.get("/dashboard")
def dashboard(s: TenantDb, business_id: BusinessId):
    usage = usage_of(s, business_id)
    biz = s.get_one(Business, business_id)
    owed = s.execute(select(Invoice.currency, func.count(), func.sum(Invoice.total)).where(
        Invoice.status == "sent", Invoice.payment_status == "unpaid").group_by(Invoice.currency).order_by(Invoice.currency)).all()
    counts = dict(s.execute(select(Invoice.status, func.count()).group_by(Invoice.status)).all())
    accounts = s.scalars(select(SmtpAccount).where(SmtpAccount.deleted_at.is_(None))).all()
    paused = s.scalar(select(func.count()).select_from(Batch).where(Batch.paused_reason != ""))
    queued = dict(s.execute(select(Send.smtp_account_id, func.count()).where(
        Send.status == "queued", Send.kind != "reminder").group_by(Send.smtp_account_id)).all())
    held = [{"count": queued[a.id], **h} for a in accounts if a.id in queued and (h := sender.holding(s, biz, a)) and h["why"] != "account"]
    recent = s.scalars(select(Invoice).order_by(Invoice.created_at.desc(), Invoice.number.desc()).limit(6)).all()
    # Reminders that did not get through, until two days after the appointment.
    missed = s.execute(select(Appointment, Send).outerjoin(Send, and_(
        Send.appointment_id == Appointment.id, Send.kind == "reminder", Send.status != "cancelled")).where(
        Appointment.status != "cancelled", Appointment.starts_at > now() - timedelta(days=2),
        or_(Send.status.in_(["failed", "unknown"]), Send.bounced_at.is_not(None),
            and_(Send.id.is_(None), Appointment.email_problem != ""))).order_by(Appointment.starts_at).limit(10)).all()
    coming = select(Appointment).where(Appointment.starts_at > now(), Appointment.status != "cancelled")
    return {
        "missed_reminders": [{"id": a.id, "client": a.client_name, "phone": a.client_phone, "starts_at": a.starts_at,
                              "why": (x.bounce_detail or "The email came back") if x and x.bounced_at
                              else x.server_response if x else a.email_problem} for a, x in {a.id: (a, x) for a, x in missed}.values()],
        "time_requests": s.scalar(select(func.count()).select_from(
            coming.where(or_(Appointment.requested_start.is_not(None), Appointment.status == "pending")).subquery())),
        "coming": [{"id": a.id, "service": a.service_name, "client_name": a.client_name, "starts_at": a.starts_at,
                    "status": a.status} for a in s.scalars(coming.order_by(Appointment.starts_at).limit(5))],
        "timezone": biz.timezone, "held": held,
        "has_services": bool(s.scalar(select(Service.id).where(Service.active).limit(1))),
        "unclear": s.scalar(select(func.count()).select_from(Send).where(Send.status == "unknown")),
        "usage": usage, "unpaid": sum(n for _, n, _ in owed),
        "unpaid_totals": [{"currency": c, "total": f"{total:.2f}"} for c, _, total in owed], "counts": counts,
        "smtp_ready": any(a.status == "ok" for a in accounts), "smtp_count": len(accounts),
        "smtp_problem": next((a.label for a in accounts if a.status == "failed"), None),
        "paused_batches": paused, "details_ready": bool(biz.address and (biz.upi_id and biz.currency == "INR" or biz.payment_link)),
        "daily_limit": pace.business_limit(s, biz), "sent_today": sender.sent_today(s, Send.business_id, business_id),
        "recent": [_invoice_row(i) for i in recent],
    }


@router.get("/usage")
def usage(s: TenantDb, business_id: BusinessId, p: int = 1):
    summary = usage_of(s, business_id)
    rows, more = page(s, _with_subject(select(LedgerEntry, SUBJECT).outerjoin(Send, Send.id == LedgerEntry.send_id))
                      .order_by(LedgerEntry.id.desc()), p)
    payments = s.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(24)).all()
    return {"usage": summary, "more": more,
            "history": [{"id": e.id, "at": e.created_at, "kind": e.kind, "available": e.available, "held": e.held,
                         "used": e.used, "note": e.note, "about": about} for e, about in rows],
            "payments": [{"id": x.id, "kind": x.kind, "plan": x.plan_code, "interval": x.interval, "amount": x.amount,
                          "paid_on": x.paid_on, "method": x.method, "reference": x.reference, "undone_at": x.undone_at} for x in payments]}


class SettingsIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: Email
    phone: str = Field(default="", max_length=30)
    address: str = Field(default="", max_length=600)
    upi_id: str = Field(default="", max_length=100)
    payment_link: str = Field(default="", max_length=500)
    invoice_prefix: str = Field(default="", max_length=12, pattern=r"^[A-Za-z0-9/_-]*$")
    next_invoice_number: int = Field(ge=1, le=99_999_999)
    # Fields that are not sent stay as they are.
    currency: str = "INR"
    default_tax: Literal["tax", "gst"] = "tax"
    gstin: str = Field(default="", max_length=40)
    state_code: str = Field(default="", max_length=60)
    tax_name: str = Field(default="Tax", max_length=30)
    tax_number: str = Field(default="", max_length=40)
    tax_invoice_prefix: str = Field(default="GST/", max_length=4, pattern=r"^[A-Za-z0-9/-]*$")
    next_tax_invoice_number: int = Field(default=1, ge=1, le=999_999)
    email_shows_tax: bool = False
    timezone: str = Field(default=HOME, max_length=60)

    @field_validator("currency")
    @classmethod
    def known_currency(cls, v):
        if v not in CURRENCIES:
            raise ValueError("Choose a currency from the list")
        return v

    _timezone = field_validator("timezone")(lambda v: read_zone(v))
    _gstin = field_validator("gstin")(lambda v: tax.read_gstin(v))
    _state = field_validator("state_code")(lambda v: tax.read_state(v, "State"))
    _tax_name = field_validator("tax_name")(lambda v: " ".join(v.split()) or "Tax")

    @field_validator("upi_id")
    @classmethod
    def upi(cls, v):
        v = v.strip()
        if v and not re.fullmatch(r"[A-Za-z0-9._-]{2,64}@[A-Za-z][A-Za-z0-9.-]{1,63}", v):
            raise ValueError("The UPI ID should look like name@bank")
        return v

    @field_validator("payment_link")
    @classmethod
    def link(cls, v):
        v = v.strip()
        if v and not re.fullmatch(r"https://[^\s/]+\.[^\s]+", v):
            raise ValueError("The payment link must start with https://")
        return v


@router.get("/settings")
def get_settings(s: TenantDb, business_id: BusinessId):
    biz = s.get_one(Business, business_id)
    year = tax.tax_year(today())
    counter = s.get(TaxCounter, (business_id, year))
    return {k: getattr(biz, k) for k in SettingsIn.model_fields if k != "next_tax_invoice_number"} | {
        "next_tax_invoice_number": counter.next_number if counter else 1, "tax_year": year, "gst_rates": tax.gst_rates(),
        "timezones": zones()[0], "coming_appointments": s.scalar(select(func.count()).select_from(Appointment).where(
            Appointment.starts_at > now(), Appointment.status != "cancelled")),
        "currencies": [{"code": k, "name": v[0]} for k, v in CURRENCIES.items()],
        "has_logo": s.scalar(select(Business.logo.is_not(None)).where(Business.id == business_id))}


@router.put("/settings")
def save_settings(data: SettingsIn, s: TenantDb, business_id: BusinessId):
    biz = ledger.lock_business(s, business_id)
    values = data.model_dump(exclude_unset=True)
    number = values.pop("next_tax_invoice_number", None)
    for k, v in values.items():
        setattr(biz, k, v.strip() if isinstance(v, str) else v)
    if biz.gstin:
        if "state_code" in values and biz.state_code and biz.state_code != biz.gstin[:2]:
            raise Problem(f"This GSTIN belongs to {tax.STATES[biz.gstin[:2]]}. Choose the same state.", field="state_code")
        biz.state_code = biz.gstin[:2]
    if biz.default_tax == "gst" and not biz.gstin:
        raise Problem("Only a business with a GSTIN can charge GST. Add your GSTIN first.", field="gstin")
    if biz.default_tax == "gst" and biz.currency != "INR":
        raise Problem("GST invoices must be in rupees. Choose plain tax, or Indian rupee.", field="currency")
    # Countries such as Australia also have a GST. In rupees the name would get around the Indian rules.
    if re.search(r"[CSI]GST|UTGST" + ("|GST" if biz.currency == "INR" else ""), biz.tax_name, re.I):
        raise Problem("To charge GST, choose GST as the tax type. Use another name for plain tax.", field="tax_name")
    if number:
        invoicing.tax_counter(s, business_id, tax.tax_year(today())).next_number = number
    activity.record(s, "customer", "Business settings changed", "", business_id)
    s.commit()
    return {"ok": True}


def picture(file: UploadFile, size: tuple[int, int], form: str) -> bytes:
    raw = file.file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise Problem("The picture must be smaller than 2 MB.")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > 25_000_000:
                raise Problem("The picture is too large. Use one up to 5000 pixels wide.")
            image = ImageOps.exif_transpose(image).convert("RGBA")
            image.thumbnail(size)
            if form == "JPEG":  # JPEG has no transparency, so put it on white
                image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image).convert("RGB")
            out = io.BytesIO()
            image.save(out, form)  # saving again removes anything hidden in the file, such as a location
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise Problem("Use a PNG, JPG or WebP picture.")
    return out.getvalue()


@router.post("/settings/logo")
def upload_logo(s: TenantDb, business_id: BusinessId, file: Annotated[UploadFile, File()]):
    s.get_one(Business, business_id).logo = picture(file, (480, 240), "PNG")
    s.commit()
    return {"ok": True}


@router.delete("/settings/logo")
def delete_logo(s: TenantDb, business_id: BusinessId):
    s.get_one(Business, business_id).logo = None
    s.commit()
    return {"ok": True}


@router.get("/settings/logo")
def logo(s: TenantDb, business_id: BusinessId):
    data = s.scalar(select(Business.logo).where(Business.id == business_id))
    if not data:
        raise Problem("No logo.", 404)
    return Response(data, media_type="image/png")


# --- SMTP accounts ------------------------------------------------------------------------

class SmtpIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    from_name: str = Field(min_length=1, max_length=120)
    from_email: Email
    host: str = Field(min_length=3, max_length=253)
    port: int = Field(ge=1, le=65535)
    security: Literal["ssl", "starttls", "none"]
    username: str = Field(default="", max_length=320)
    password: str = Field(default="", max_length=500)  # empty keeps the saved one
    daily_limit: int = Field(ge=1, le=100_000)
    imap_host: str = Field(default="", max_length=253)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_username: str = Field(default="", max_length=320)
    imap_password: str = Field(default="", max_length=500)

    @field_validator("from_name", "label")
    @classmethod
    def one_line(cls, v):
        return " ".join(v.split())


def _smtp_row(s, a: SmtpAccount) -> dict:
    """Passwords are never part of this."""
    biz = s.get_one(Business, a.business_id)
    sent, limit = sender.sent_today(s, Send.smtp_account_id, a.id), pace.account_limit(biz, a)
    kept = sender.reminders_today(s, Send.smtp_account_id, a.id)
    first = "waiting" if a.check_waiting else "unchecked"
    keys = ("id", "label", "from_name", "from_email", "host", "port", "security", "username", "daily_limit", "status",
            "status_detail", "tested_at", "checked_at", "check_waiting", "check_problem", "dns_fixes", "pause_reason", "imap_host",
            "imap_port", "imap_username", "imap_status", "imap_detail")
    return {k: getattr(a, k) for k in keys} | {
        k: first if getattr(a, k) == "unchecked" else getattr(a, k) for k in domaincheck.CHECKS} | {
        "verified": pace.verified(a), "provider": providers.choice_for(a.host)["id"], "free_address": providers.is_free(a.from_email),
        "fixed_limit": biz.daily_limit is not None, "today_left": sender.today_left(s, biz, a), "hold": sender.holding(s, biz, a),
        "today_limit": limit, "limit_reached": sent + kept >= limit, "reminders_today": kept,
        # The limit cannot grow while nobody can see the bounces.
        "needs_bounce_inbox": pace.verified(a) and biz.daily_limit is None and a.imap_status != "ok" and limit < a.daily_limit,
        "paused_until": a.paused_until if a.paused_until and a.paused_until > now() else None,
        "sent_today": sent,
        "waiting": s.scalar(select(func.count()).select_from(Send).where(
            Send.smtp_account_id == a.id, Send.status == "queued"))}


def _account(s, id: UUID) -> SmtpAccount:
    return find(s, SmtpAccount, id, deleted_at=None)


@router.get("/smtp/providers")
def smtp_providers(_: BusinessId):
    return providers.CHOICES


@router.get("/smtp")
def smtp_list(s: TenantDb):
    rows = s.scalars(select(SmtpAccount).where(SmtpAccount.deleted_at.is_(None)).order_by(SmtpAccount.created_at))
    return [_smtp_row(s, a) for a in rows]


def _apply_smtp(a: SmtpAccount, d: SmtpIn) -> None:
    before = (a.from_email, a.host, a.username)
    local = settings().allow_private_smtp
    if not local and d.port not in SMTP_PORTS:
        raise Problem("Use port 465, 587 or 2525.", field="port")
    if not local and d.security == "none":
        raise Problem("Choose SSL or STARTTLS.", field="security")
    if d.imap_host and not local and d.imap_port not in IMAP_PORTS:
        raise Problem("Use port 993 for the bounce inbox.", field="imap_port")
    moved = a.host is not None and (a.host, a.port, a.username) != (d.host.strip(), d.port, d.username.strip())
    if moved and not d.password and a.password_enc:
        # Otherwise a saved password could be sent to a different server.
        raise Problem("Enter the password again, because the server or username changed.", field="password")
    imap_moved = (a.imap_host or "", a.imap_username or "") != (d.imap_host.strip(), d.imap_username.strip())
    if d.imap_host and not d.imap_password and (imap_moved or not a.imap_password_enc):
        raise Problem("Enter the inbox password.", field="imap_password")
    for k in ("label", "from_name", "from_email", "port", "security", "daily_limit", "imap_port"):
        setattr(a, k, getattr(d, k))
    a.host, a.username = d.host.strip(), d.username.strip()
    a.imap_host, a.imap_username = d.imap_host.strip(), d.imap_username.strip()
    if d.password:
        a.password_enc = encrypt(d.password)
    if not a.password_enc:
        a.password_enc = encrypt("")
    if d.imap_password:
        a.imap_password_enc = encrypt(d.imap_password)
    if imap_moved:
        a.imap_uidvalidity = a.imap_last_uid = 0
        a.imap_since = None
    if not a.imap_host:
        a.imap_password_enc = ""
    a.imap_status = "untested" if a.imap_host else "off"
    a.imap_detail = ""
    a.status, a.status_detail, a.paused_until, a.pause_reason = "untested", "", None, ""
    if before != (a.from_email, a.host, a.username):  # another sender: it has to earn its limit itself
        a.spf = a.dkim = a.dmarc = "unchecked"
        a.check_waiting, a.check_problem, a.check_sent_at, a.checked_at, a.dns_fixes = False, "", None, None, []
        a.warm_step, a.warm_since = 0, now()


@router.post("/smtp")
def smtp_create(data: SmtpIn, s: TenantDb, business_id: BusinessId):
    if s.scalar(select(func.count()).select_from(SmtpAccount).where(SmtpAccount.deleted_at.is_(None))) >= 10:
        raise Problem("You can connect up to 10 email accounts.")
    if data.username and not data.password:
        raise Problem("Enter the password.", field="password")
    a = SmtpAccount(business_id=business_id)
    _apply_smtp(a, data)
    s.add(a)
    activity.record(s, "customer", "Email account added", data.from_email, business_id)
    s.commit()
    return {"id": a.id}


@router.put("/smtp/{id}")
def smtp_update(id: UUID, data: SmtpIn, s: TenantDb, business_id: BusinessId):
    _apply_smtp(_account(s, id), data)
    activity.record(s, "customer", "Email account changed", data.from_email, business_id)
    s.commit()
    return {"ok": True}


@router.delete("/smtp/{id}")
def smtp_delete(id: UUID, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    a = _account(s, id)
    if s.scalar(select(func.count()).select_from(Send).where(
            Send.smtp_account_id == id, Send.status.in_(["queued", "sending"]))):
        raise Problem("Emails or appointment reminders are still waiting on this account. Cancel them in Email activity first.", 409)
    a.deleted_at, a.password_enc, a.imap_password_enc = now(), "", ""
    activity.record(s, "customer", "Email account removed", a.from_email, business_id)
    s.commit()
    return {"ok": True}


@router.post("/smtp/{id}/test")
def smtp_test(id: UUID, s: TenantDb, business_id: BusinessId):
    """Sign in to the server, send a check email, and try the bounce inbox if there is one."""
    rate_limit("smtp-test", str(business_id), 20, 900)
    a = _account(s, id)
    a.tested_at = now()
    try:
        server = sender.connect(a)
        try:
            domaincheck.start_check(server, a, secrets.token_hex(12))
        finally:
            server.close()
        a.status, a.status_detail = "ok", ""
        if a.pause_reason != "daily limit":  # a test does not lift the provider's limit
            a.paused_until, a.pause_reason = None, ""
    except smtplib.SMTPAuthenticationError as e:
        a.status = "failed"
        a.status_detail = providers.refused(a.host, e.smtp_error)
    except Problem as e:
        a.status, a.status_detail = "failed", e.message
    except (OSError, smtplib.SMTPException) as e:
        a.status, a.status_detail = "failed", f"Could not connect. Check the server name, port and security. ({sender._text(e)})"
    if a.status == "ok" and settings().sender_checks and not a.dns_fixes:
        # Shows what is surely missing at once. The check email decides the rest a minute later.
        a.dns_fixes = domaincheck.dns_fixes(a.from_email, a.host, {c: getattr(a, c) for c in domaincheck.CHECKS})
    if a.imap_host:
        try:
            bounces.open_inbox(a).logout()
            a.imap_status, a.imap_detail = "ok", ""
        except (OSError, imaplib.IMAP4.error, Problem) as e:
            a.imap_status, a.imap_detail = "failed", providers.inbox_problem(a.imap_host, e)
    s.commit()
    if a.status == "ok":
        start_task(send_account, str(a.id))
    return _smtp_row(s, a)


# --- Invoices -----------------------------------------------------------------------------

def like(q: str) -> str:
    return "%" + re.sub(r"([%_\\])", r"\\\1", q.strip()) + "%"


def _invoice_row(i: Invoice) -> dict:
    return {"id": i.id, "number": i.number, "status": i.status, "payment_status": i.payment_status,
            "client_name": i.client_name, "client_email": i.client_email, "issue_date": i.issue_date,
            "due_date": i.due_date, "total": i.total, "currency": i.currency, "taken_down": i.taken_down_at is not None}


@router.get("/invoices")
def invoice_list(s: TenantDb, q: str = "", status: str = "", p: int = 1):
    query = select(Invoice).order_by(Invoice.created_at.desc(), Invoice.number.desc())
    if status in ("draft", "queued", "sent", "failed", "unknown"):
        query = query.where(Invoice.status == status)
    elif status == "paid":
        query = query.where(Invoice.payment_status == "paid")
    elif status == "unpaid":
        query = query.where(Invoice.payment_status == "unpaid", Invoice.status != "draft")
    if q.strip():
        term = like(q)
        query = query.where(or_(Invoice.number.ilike(term), Invoice.client_name.ilike(term), Invoice.client_email.ilike(term)))
    rows, more = page(s, query, p)
    return {"rows": [_invoice_row(i) for i, in rows], "more": more}


class CreateInvoice(BaseModel):
    key: Key
    invoice: InvoiceIn


@router.post("/invoices")
def invoice_create(data: CreateInvoice, s: TenantDb, business_id: BusinessId):
    result = invoicing.once(s, business_id, data.key, lambda: {
        "id": str(invoicing.create(s, s.get_one(Business, business_id), data.invoice).id)})
    s.commit()
    return result


def _blocked(x: Send) -> bool:
    """Whether a bounce stops new emails to this address. Looked up once per request."""
    if not x.bounced_at and not x.rejected_address:
        return False
    s = object_session(x)
    if "bounced_addresses" not in s.info:
        s.info["bounced_addresses"] = set(s.scalars(select(Suppression.email).where(
            Suppression.business_id == x.business_id, Suppression.reason == "hard_bounce")))
    return x.to_email in s.info["bounced_addresses"]


def send_row(x: Send, about: str = "") -> dict:
    """`about` is the invoice number, the service, the title of the invitation or proposal, or the subject."""
    return {"id": x.id, "batch_id": x.batch_id, "kind": x.kind, "about": about, "to": x.to_email,
            "about_id": x.proposal_version.proposal_id if x.proposal_version_id else x.invoice_id or x.appointment_id or x.invitation_id or x.mailing_id,
            "status": x.status, "code": x.server_code, "response": x.server_response, "attempts": x.attempts,
            "not_before": x.not_before if x.status == "queued" else None, "hold": sender.waiting_for(object_session(x), x),
            "at": x.finished_at or x.claimed_at or x.created_at, "bounced_at": x.bounced_at,
            "bounce_kind": x.bounce_kind, "bounce_detail": x.bounce_detail, "blocked": _blocked(x)}


@router.get("/invoices/{id}")
def invoice_get(id: UUID, s: TenantDb):
    i = find(s, Invoice, id)
    sends = s.scalars(select(Send).where(Send.invoice_id == id).order_by(Send.created_at.desc())).all()
    return _invoice_row(i) | {
        "client_address": i.client_address, "notes": i.notes, "paid_on": i.paid_on,
        "items": [{"description": x.description, "quantity": x.quantity, "unit_price": x.unit_price,
                   "amount": x.amount, "hsn": x.hsn, "tax_rate": tax.nice_rate(x.tax_rate or 0)} for x in i.items],
        "client_tax_id": i.client_tax_id, "place_of_supply": i.place_of_supply, "reverse_charge": i.reverse_charge,
        "tax_type": i.tax_kind,
        # An uploaded proposal's total is what the client agreed to pay, so tax starts as a part of it.
        "prices_include_tax": i.prices_include_tax or (i.check_tax and not i.tax_kind), "tax": tax_of(i),
        "url": invoice_url(i) if any(x.status not in NEVER_SENT for x in sends) and not i.taken_down_at else None,
        "sends": [send_row(x, i.number) for x in sends],
        "can_edit": i.status in ("draft", "failed") and all(x.status in NEVER_SENT for x in sends),
        "can_delete": not sends,
        "check_tax": i.check_tax, "proposal": _proposal_of(s, i.proposal_id),
        "blocked": s.scalar(select(Suppression.reason).where(Suppression.email == i.client_email))}


def _proposal_of(s, id: UUID | None) -> dict | None:
    """The proposal behind an invoice or appointment, with the title of its newest version."""
    if not id:
        return None
    title = s.scalar(select(ProposalVersion.title).where(ProposalVersion.proposal_id == id).order_by(ProposalVersion.number.desc()).limit(1))
    return {"id": id, "title": title, "source": s.get_one(Proposal, id).source}


@router.post("/invoices/{id}/tax-checked")
def invoice_tax_checked(id: UUID, s: TenantDb, business_id: BusinessId):
    """An uploaded proposal only has a total, so the business says that it looked at the tax."""
    ledger.lock_business(s, business_id)
    i = find(s, Invoice, id)
    if i.check_tax:
        i.check_tax = False
        activity.record(s, "customer", "Invoice tax checked", i.number, business_id)
    s.commit()
    return {"ok": True}


@router.put("/invoices/{id}")
def invoice_update(id: UUID, data: InvoiceIn, s: TenantDb, business_id: BusinessId):
    invoicing.update(s, ledger.lock_business(s, business_id), find(s, Invoice, id), data)
    s.commit()
    return {"ok": True}


@router.delete("/invoices/{id}")
def invoice_delete(id: UUID, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    invoicing.delete(s, find(s, Invoice, id))
    s.commit()
    return {"ok": True}


@router.get("/invoices/{id}/pdf")
def invoice_pdf(id: UUID, s: TenantDb, business_id: BusinessId):
    """The exact file that was sent. For a draft, a preview made now."""
    inv = find(s, Invoice, id)
    file = s.scalar(select(InvoiceFile).join(Send, Send.file_id == InvoiceFile.id).where(
        Send.invoice_id == id, Send.status.not_in(NEVER_SENT)).order_by(Send.created_at.desc()).limit(1))
    data = file.pdf if file else make_file(s.get_one(Business, business_id), inv).pdf
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{pdf_name(inv.number)}"'})


class Paid(BaseModel):
    paid: bool
    paid_on: date | None = None


@router.post("/invoices/{id}/paid")
def invoice_paid(id: UUID, data: Paid, s: TenantDb, business_id: BusinessId):
    i = find(s, Invoice, id)
    i.payment_status = "paid" if data.paid else "unpaid"
    i.paid_on = (data.paid_on or today(s.get_one(Business, business_id).timezone)) if data.paid else None
    s.commit()
    return {"ok": True}


class SendIn(BaseModel):
    key: Key
    smtp_account_id: UUID
    invoice_ids: list[UUID] = Field(min_length=1, max_length=500)


@router.post("/invoices/send")
def invoice_send(data: SendIn, s: TenantDb, business_id: BusinessId):
    def make():
        bulk.allowed(s.get_one(Business, business_id), len(data.invoice_ids))
        batch = invoicing.queue(s, s.get_one(Business, business_id), _account(s, data.smtp_account_id), data.invoice_ids)
        activity.record(s, "customer", "Emails queued", f"{batch.size} invoices", business_id)
        return {"batch_id": str(batch.id), "queued": batch.size}
    result = invoicing.once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


# --- CSV upload ---------------------------------------------------------------------------

@router.get("/csv/template")
def csv_template():
    out = io.StringIO()
    w = csvlib.writer(out)
    w.writerow(["Client name", "Client email", "Client address", "Description", "Quantity", "Price", "Invoice date", "Due date", "Notes",
                "Tax rate (%)", "Prices include tax", "Client tax number", "CGST (%)", "SGST (%)", "IGST (%)", "Place of supply", "HSN/SAC", "Reverse charge"])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="clivoy-invoices.csv"'})


def csv_file(file: UploadFile, fields: dict) -> dict:
    raw = file.file.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise Problem("The file must be smaller than 1 MB.")
    content = invoicing.decode_csv(raw)
    headers, rows = invoicing.read_csv(content)
    return {"content": content, "headers": headers, "rows": len(rows), "sample": rows[:3],
            "mapping": invoicing.guess_mapping(headers, fields),
            "fields": [{"name": k, "label": v[0], "required": v[1], "tax": k in invoicing.TAX_FIELDS} for k, v in fields.items()]}


@router.post("/csv/read")
def csv_read(_: BusinessId, file: Annotated[UploadFile, File()]):
    return csv_file(file, invoicing.FIELDS)


class CsvIn(BaseModel):
    content: str = Field(max_length=1_200_000)
    mapping: dict[str, str]


class CsvCreate(CsvIn):
    key: Key
    skip_errors: bool = False


@router.post("/csv/preview")
def csv_preview(data: CsvIn, s: TenantDb, business_id: BusinessId):
    biz = s.get_one(Business, business_id)
    rows = invoicing.preview(data.content, data.mapping, biz)
    good = [r["data"] for r in rows if r["data"]]
    blocked = set(s.scalars(select(Suppression.email).where(Suppression.email.in_({d.client_email for d in good}))))
    return {"currency": biz.currency, "total": f"{sum(r['result'].total for r in rows if r['data']):.2f}",
            "rows": [{"row": r["row"], "errors": r["errors"]} | ({
                "client_name": d.client_name, "client_email": d.client_email, "description": d.items[0].description,
                "issue_date": d.issue_date, "due_date": d.due_date, "total": f"{r['result'].total:.2f}",
                "tax_rate": tax.nice_rate(d.items[0].tax_rate),
                "blocked": d.client_email in blocked} if (d := r["data"]) else {}) for r in rows]}


@router.post("/csv/create")
def csv_create(data: CsvCreate, s: TenantDb, business_id: BusinessId):
    rows = invoicing.preview(data.content, data.mapping, s.get_one(Business, business_id))
    good = [r["data"] for r in rows if r["data"]]
    if len(good) < len(rows) and not data.skip_errors:
        raise Problem("Some rows have errors. Fix them, or choose to skip them.")
    if not good:
        raise Problem("No row can be used.")

    def make():
        biz = s.get_one(Business, business_id)
        return {"ids": [str(invoicing.create(s, biz, d).id) for d in good]}
    result = invoicing.once(s, business_id, data.key, make)
    s.commit()
    return result


# --- Email activity -----------------------------------------------------------------------

SUBJECT = func.coalesce(Invoice.number, Appointment.service_name, Invitation.title, ProposalVersion.title, Mailing.subject)


def _with_subject(query):
    return (query.outerjoin(Invoice, Invoice.id == Send.invoice_id)
            .outerjoin(Appointment, Appointment.id == Send.appointment_id)
            .outerjoin(Invitation, Invitation.id == Send.invitation_id)
            .outerjoin(ProposalVersion, ProposalVersion.id == Send.proposal_version_id)
            .outerjoin(Mailing, Mailing.id == Send.mailing_id))


@router.get("/emails")
def emails(s: TenantDb, status: Annotated[str, Query(max_length=10)] = "", p: int = 1):
    query = _with_subject(select(Send, SUBJECT)).order_by(Send.created_at.desc(), Send.id)
    if status == "bounced":
        query = query.where(Send.bounced_at.is_not(None))
    elif status:
        query = query.where(Send.status == status)
    rows, more = page(s, query, p)
    open_batches = s.execute(
        select(Batch, func.count().filter(Send.status == "queued"), func.count().filter(Send.status == "accepted"),
               SmtpAccount.label)
        .join(Send, Send.batch_id == Batch.id).join(SmtpAccount, SmtpAccount.id == Batch.smtp_account_id)
        .where(Send.kind != "reminder")  # booked for later, so not a queue to watch
        .group_by(Batch.id, SmtpAccount.label).having(func.count().filter(Send.status == "queued") > 0)
        .order_by(Batch.created_at)).all()
    return {"rows": [send_row(x, n) for x, n in rows], "more": more,
            "batches": [{"id": b.id, "size": b.size, "waiting": w, "accepted": a, "account": label,
                         "paused": b.paused_reason, "at": b.created_at} for b, w, a, label in open_batches]}


@router.post("/batches/{id}/cancel")
def cancel_batch(id: UUID, s: TenantDb, business_id: BusinessId):
    """Stops emails that have not started. Held emails go back to the balance."""
    ledger.lock_business(s, business_id)
    find(s, Batch, id)
    waiting = s.scalars(select(Send).where(Send.batch_id == id, Send.status == "queued").with_for_update()).all()
    for x in waiting:
        sender.finish(s, x, "cancelled", response="Cancelled by you")
    activity.record(s, "customer", "Batch cancelled", f"{len(waiting)} emails", business_id)
    s.commit()
    return {"cancelled": len(waiting)}


@router.post("/emails/{id}/cancel")
def cancel_email(id: UUID, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    x = find(s, Send, id)
    s.refresh(x)
    if x.status != "queued":
        raise Problem("This email is no longer waiting.", 409)
    sender.finish(s, x, "cancelled", response="Cancelled by you")
    activity.record(s, "customer", "Email cancelled", x.kind, business_id)
    s.commit()
    return {"ok": True}


class Unblock(BaseModel):
    email: Email


@router.post("/blocked/remove")
def unblock(data: Unblock, s: TenantDb, business_id: BusinessId):
    """Only after a bounce. Who stopped the emails themselves stays on the list."""
    ledger.lock_business(s, business_id)
    row = s.scalar(select(Suppression).where(Suppression.business_id == business_id, Suppression.email == data.email))
    if not row:
        raise Problem("This address is not blocked.", 404)
    if row.reason != "hard_bounce":
        raise Problem("This person stopped your emails, so only they can change that.", 409)
    s.delete(row)
    activity.record(s, "customer", "Address unblocked after a bounce", data.email, business_id)
    s.commit()
    return {"ok": True}


class Resolve(BaseModel):
    was_sent: bool


@router.post("/emails/{id}/resolve")
def resolve(id: UUID, data: Resolve, s: TenantDb, business_id: BusinessId):
    ledger.lock_business(s, business_id)
    x = find(s, Send, id)
    s.refresh(x)
    sender.resolve_unknown(s, x, data.was_sent)
    activity.record(s, "customer", "Unclear email resolved", "sent" if data.was_sent else "not sent", business_id)
    s.commit()
    return {"ok": True}
