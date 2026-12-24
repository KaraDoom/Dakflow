"""Invoice snapshot, PDF and email. The snapshot is stored with the PDF so the public page
always shows exactly what was sent."""
import base64
import hashlib
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlencode

import segno
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from weasyprint import HTML
from weasyprint.urls import URLFetcher

from .config import settings
from .models import Business, Invoice, InvoiceFile


logging.getLogger("weasyprint.progress").setLevel(logging.WARNING)


def money(value) -> str:
    """12345678.5 -> ₹1,23,45,678.50 (Indian grouping)."""
    whole, paise = f"{Decimal(value):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + "." + paise


def nice_date(value) -> str:
    if not value:
        return ""
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{d.day} {d:%b %Y}"


def nice_qty(value) -> str:
    text = f"{Decimal(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True,
                   undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
templates.filters.update(money=money, nice_date=nice_date, nice_qty=nice_qty)


class _DataOnly(URLFetcher):
    """The PDF may only use pictures that are already inside the page."""

    def fetch(self, url, headers=None):
        if not url.startswith("data:"):
            raise ValueError("outside resources are blocked")
        return super().fetch(url, headers)


def upi_url(snap: dict) -> str:
    if not snap["business"]["upi_id"]:
        return ""
    return "upi://pay?" + urlencode({
        "pa": snap["business"]["upi_id"], "pn": snap["business"]["name"], "am": snap["total"], "cu": "INR",
        "tn": f"Invoice {snap['number']}"}, quote_via=quote, safe="@")


def qr_data_uri(data: str) -> str:
    return segno.make(data, error="m").svg_data_uri(scale=4, border=2) if data else ""


def snapshot(biz: Business, inv: Invoice) -> dict:
    logo = "data:image/png;base64," + base64.b64encode(biz.logo).decode() if biz.logo else ""
    return {
        "number": inv.number, "issue_date": inv.issue_date.isoformat(),
        "due_date": inv.due_date.isoformat() if inv.due_date else "", "notes": inv.notes,
        "total": f"{inv.total:.2f}",
        "business": {"name": biz.name, "address": biz.address, "email": biz.email, "phone": biz.phone,
                     "upi_id": biz.upi_id, "payment_link": biz.payment_link, "logo": logo},
        "client": {"name": inv.client_name, "email": inv.client_email, "address": inv.client_address},
        "items": [{"description": i.description, "quantity": str(i.quantity), "unit_price": f"{i.unit_price:.2f}",
                   "amount": f"{i.amount:.2f}"} for i in inv.items],
    }


def pdf(snap: dict) -> bytes:
    html = templates.get_template("invoice_pdf.html").render(inv=snap, qr=qr_data_uri(upi_url(snap)))
    return HTML(string=html, url_fetcher=_DataOnly()).write_pdf()


def make_file(biz: Business, inv: Invoice) -> InvoiceFile:
    snap = snapshot(biz, inv)
    data = pdf(snap)
    return InvoiceFile(business_id=biz.id, invoice_id=inv.id, sha256=hashlib.sha256(data).hexdigest(),
                       snapshot=snap, pdf=data)


def invoice_url(inv: Invoice) -> str:
    return f"{settings().public_url}/i/{inv.public_token}"


def pdf_name(number: str) -> str:
    return "invoice-" + "".join(c if c.isalnum() and c.isascii() or c in "-_" else "-" for c in number) + ".pdf"
