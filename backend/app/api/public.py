import re
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import inspect, select

from .. import activity, prices
from ..config import settings
from ..db import system_session
from ..errors import Problem
from ..invoicing import Email
from ..models import (AbuseReport, Application, Appointment, Business, Calendar, CompanyDetails, Invitation, Invoice, InvoiceFile,
                      ProposalVersion, Send, User)
from ..render import pdf_name, qr_data_uri, upi_url
from ..security import unsign
from ..sender import suppress
from ..services import live
from ..tasks import system_email
from .common import client_ip, rate_limit, start_task

router = APIRouter(prefix="/public")


@router.get("/site")
def site():
    with system_session() as s:
        saved = s.get(CompanyDetails, 1)
        return {"plans": prices.current(s), "company": saved.details if saved else {}}


class ApplicationIn(BaseModel):
    business_name: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(min_length=1, max_length=200)
    email: Email
    phone: str = Field(min_length=6, max_length=30)
    city: str = Field(default="", max_length=100)
    website: str = Field(default="", max_length=300)
    about: str = Field(min_length=1, max_length=2000)
    email_provider: str = Field(default="", max_length=100)
    plan_code: str = Field(default="", max_length=30)
    gst_registered: bool
    company: str = Field(default="", max_length=200)  # hidden field that only bots fill in


@router.post("/applications")
def apply(data: ApplicationIn, request: Request):
    rate_limit("apply", client_ip(request), 5, 3600)
    if data.company:
        return {"ok": True}
    with system_session() as s:
        chosen = prices.plan(s, data.plan_code)
        values = data.model_dump(exclude={"company"}) | {"plan_code": chosen["code"] if chosen else ""}
        s.add(Application(**values))
        activity.record(s, "visitor", "Application received", data.business_name)
        s.commit()
    start_task(system_email, live().admin_notify_email, f"New application: {data.business_name}",
               f"Business: {data.business_name}\nContact: {data.contact_name}\nEmail: {data.email}\n"
               f"Phone: {data.phone}\nCity: {data.city}\nRegistered for tax: {'yes' if data.gst_registered else 'no'}\n"
               f"Plan: {chosen['name'] if chosen else 'not chosen'}\n\nReview it: {settings().public_url}/admin/applications\n")
    return {"ok": True}


def _shown_invoice(s, token: str) -> tuple[Invoice, InvoiceFile]:
    """An invoice page exists once the invoice has been queued, and shows the latest sent file."""
    inv = s.scalar(select(Invoice).where(Invoice.public_token == token))
    if not inv or inv.taken_down_at:
        raise Problem("This invoice is not available.", 404)
    file = s.scalar(select(InvoiceFile).join(Send, Send.file_id == InvoiceFile.id)
                    .where(Send.invoice_id == inv.id, Send.status.not_in(["failed", "cancelled"])).order_by(Send.created_at.desc()).limit(1))
    if not file:
        raise Problem("This invoice is not available.", 404)
    return inv, file


@router.get("/invoices/{token}")
def invoice(token: str, request: Request):
    rate_limit("invoice", client_ip(request), 120, 60)
    with system_session() as s:
        inv, file = _shown_invoice(s, token)
        upi = upi_url(file.snapshot)
        return {**file.snapshot, "paid": inv.payment_status == "paid", "upi_url": upi, "upi_qr": qr_data_uri(upi)}


@router.get("/invoices/{token}/pdf")
def invoice_pdf(token: str, request: Request):
    rate_limit("invoice", client_ip(request), 120, 60)
    with system_session() as s:
        inv, file = _shown_invoice(s, token)
        return Response(file.pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{pdf_name(inv.number)}"'})


def _opt_out_send(s, token: str) -> Send:
    value = unsign("optout", token)
    send = s.get(Send, UUID(value)) if value else None
    if not send:
        raise Problem("This link is not valid.", 404)
    return send


def _news_reader(s, token: str) -> User | None:
    """For a link in Clivoy's own news. It is signed in another way than the links in customers' emails."""
    value = unsign("news", token)
    return s.get(User, UUID(value)) if value else None


@router.get("/opt-out/{token}")
def opt_out_page(token: str):
    with system_session() as s:
        if user := _news_reader(s, token):
            return {"email": user.email, "business": "Clivoy", "news": True}
        send = _opt_out_send(s, token)
        return {"email": send.to_email, "business": s.get_one(Business, send.business_id).name}


@router.post("/opt-out/{token}")
def opt_out(token: str):
    """Also called directly by mail apps (one-click unsubscribe)."""
    with system_session() as s:
        if user := _news_reader(s, token):
            if user.news:
                user.news = False
                activity.record(s, "customer", "Stopped news from Clivoy", "", user.business_id)
            s.commit()
            return {"ok": True}
        send = _opt_out_send(s, token)
        suppress(s, send.business_id, send.to_email, "opt_out")
        activity.record(s, "visitor", "Opted out of emails", "", send.business_id)
        s.commit()
    return {"ok": True}


# Public pages a visitor can report, by the letter in their address.
PAGES = {"i": ("invoice", Invoice), "a": ("appointment", Appointment), "v": ("invitation", Invitation), "b": ("booking", Calendar),
         "p": ("proposal", ProposalVersion)}


def find_page(s, url: str):
    path = url.removeprefix(settings().public_url)
    page = re.match(r"/(?:book|embed)/([\w-]+)", path)
    if page:
        row = s.scalar(select(Calendar).where(Calendar.slug == page[1].lower()))
        return ("booking", row) if row else ("", None)
    found = re.match(r"/([iavbp])/([\w-]+)", path)
    if not found:
        return "", None
    kind, model = PAGES[found[1]]
    row = s.scalar(select(model).where(model.public_token == found[2]))
    return (kind, row) if row else ("", None)


class AbuseIn(BaseModel):
    page_url: HttpUrl
    reason: str = Field(pattern="^(scam|not_mine|spam|offensive|other)$")
    details: str = Field(default="", max_length=3000)
    reporter_email: Email | None = None


@router.post("/abuse")
def abuse(data: AbuseIn, request: Request):
    rate_limit("abuse", client_ip(request), 10, 3600)
    url = str(data.page_url)
    if not url.startswith(settings().public_url + "/"):
        raise Problem("Paste the full address of a Clivoy page.", field="page_url")
    with system_session() as s:
        kind, target = find_page(s, url)
        business_id = target.business_id if target else None
        s.add(AbuseReport(page_url=url[:500], reason=data.reason, details=data.details,
                          reporter_email=data.reporter_email or "", target_kind=kind,
                          target_id=inspect(target).identity[0] if target else None, business_id=business_id))
        activity.record(s, "visitor", "Abuse reported", data.reason, business_id)
        s.commit()
    start_task(system_email, live().admin_notify_email, "New abuse report",
               f"Reason: {data.reason}\nPage: {url}\n\nReview it: {settings().public_url}/admin/abuse\n")
    return {"ok": True}
