"""Invoice snapshot, PDF and email. The snapshot is stored with the PDF so the public page
always shows exactly what was sent."""
import base64
import hashlib
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlencode

import segno
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape
from weasyprint import HTML
from weasyprint.urls import URLFetcher

from . import tax
from .config import settings
from .models import Business, Invoice, InvoiceFile
from .timeutil import day_end, zone_label


logging.getLogger("weasyprint.progress").setLevel(logging.WARNING)


# Currencies with two digits after the point, which is how amounts are stored. Others, such as the yen
# and the Kuwaiti dinar, need different rounding.
CURRENCIES = {
    "INR": ("Indian rupee", "₹"), "USD": ("US dollar", "$"), "EUR": ("Euro", "€"), "GBP": ("British pound", "£"),
    "AED": ("UAE dirham", ""), "AUD": ("Australian dollar", "A$"), "BDT": ("Bangladeshi taka", ""),
    "BRL": ("Brazilian real", "R$"), "CAD": ("Canadian dollar", "CA$"), "CHF": ("Swiss franc", ""),
    "CNY": ("Chinese yuan", ""), "DKK": ("Danish krone", ""), "EGP": ("Egyptian pound", ""), "HKD": ("Hong Kong dollar", "HK$"),
    "IDR": ("Indonesian rupiah", ""), "ILS": ("Israeli shekel", ""), "KES": ("Kenyan shilling", ""), "LKR": ("Sri Lankan rupee", ""),
    "MXN": ("Mexican peso", "MX$"), "MYR": ("Malaysian ringgit", ""), "NGN": ("Nigerian naira", ""), "NOK": ("Norwegian krone", ""),
    "NPR": ("Nepalese rupee", ""), "NZD": ("New Zealand dollar", "NZ$"), "PHP": ("Philippine peso", ""), "PKR": ("Pakistani rupee", ""),
    "PLN": ("Polish zloty", ""), "QAR": ("Qatari riyal", ""), "SAR": ("Saudi riyal", ""), "SEK": ("Swedish krona", ""),
    "SGD": ("Singapore dollar", "S$"), "THB": ("Thai baht", ""), "TRY": ("Turkish lira", ""), "ZAR": ("South African rand", ""),
}


def symbol(currency: str) -> str:
    return CURRENCIES[currency][1] or currency + " "


def money(value, currency: str = "INR") -> str:
    """12345678.5 -> ₹1,23,45,678.50 (Indian grouping), or $12,345,678.50."""
    if currency != "INR":
        return f"{symbol(currency)}{Decimal(value):,.2f}"
    whole, paise = f"{Decimal(value):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + "." + paise


def open_until(snap: dict) -> str:
    """The last day of a proposal, in the zone it was sent in."""
    day, zone = date.fromisoformat(snap["expires_on"]), snap["timezone"]
    return f"{nice_date(day)}, end of day ({zone_label(zone, day_end(day, zone) - timedelta(minutes=1))})"


def nice_date(value) -> str:
    if not value:
        return ""
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{d.day} {d:%b %Y}"


def nice_qty(value) -> str:
    text = f"{Decimal(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def linked(text: str) -> Markup:
    """Web addresses in a line of an email can be clicked. The rest stays plain text."""
    return Markup(re.sub(r"https://[^\s<>]+", lambda m: f'<a href="{m[0]}" style="color:#26201c">{m[0][8:]}</a>', str(escape(text))))


templates = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=True,
                   undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
templates.filters.update(money=money, nice_date=nice_date, nice_qty=nice_qty, nice_rate=tax.nice_rate, open_until=open_until, linked=linked)


class _DataOnly(URLFetcher):
    """The PDF may only use pictures that are already inside the page."""

    def fetch(self, url, headers=None):
        if not url.startswith("data:"):
            raise ValueError("outside resources are blocked")
        return super().fetch(url, headers)


def upi_url(snap: dict) -> str:
    if not snap["business"]["upi_id"] or snap.get("currency", "INR") != "INR":  # UPI is for rupees only
        return ""
    return "upi://pay?" + urlencode({
        "pa": snap["business"]["upi_id"], "pn": snap["business"]["name"], "am": snap["total"], "cu": "INR",
        "tn": f"Invoice {snap['number']}"}, quote_via=quote, safe="@")


def upi_link(upi_id: str, name: str, amount, note: str) -> str:
    return "upi://pay?" + urlencode({"pa": upi_id, "pn": name, "am": f"{amount:.2f}", "cu": "INR", "tn": note[:60]}, quote_via=quote, safe="@")


def qr_data_uri(data: str) -> str:
    return segno.make(data, error="m").svg_data_uri(scale=4, border=2) if data else ""


def state_name(code: str) -> str:
    return f"{tax.STATES[code]} ({code})" if code in tax.STATES else ""


def tax_of(inv: Invoice) -> dict | None:
    """The tax part of an invoice in the form that the PDF, the email and both web pages show.
    `parts` has a name and a sum for each tax. The items carry the same parts in the same order."""
    if not inv.tax_kind:
        return None
    if inv.tax_kind == "tax":
        parts = [(inv.tax_name, 1, inv.other_tax_total, [i.other_tax for i in inv.items])]
    elif inv.place_of_supply == inv.seller_state:
        local = "UTGST" if inv.seller_state in tax.UTGST else "SGST"
        parts = [("CGST", 2, inv.cgst_total, [i.cgst for i in inv.items]), (local, 2, inv.sgst_total, [i.sgst for i in inv.items])]
    else:
        parts = [("IGST", 1, inv.igst_total, [i.igst for i in inv.items])]
    return {
        "kind": inv.tax_kind, "title": "Tax Invoice" if inv.tax_kind == "gst" else "Invoice",
        "id_label": "GSTIN" if inv.tax_kind == "gst" else "Tax number",
        "seller_id": inv.seller_tax_id, "seller_state": state_name(inv.seller_state), "client_id": inv.client_tax_id,
        "place_of_supply": state_name(inv.place_of_supply), "reverse_charge": inv.reverse_charge,
        "prices_include_tax": inv.prices_include_tax, "taxable": f"{inv.taxable_total:.2f}",
        "tax": f"{sum(p[2] for p in parts):.2f}", "parts": [{"name": n, "amount": f"{total:.2f}"} for n, _, total, _ in parts],
        "items": [{"hsn": i.hsn, "taxable": f"{i.taxable:.2f}",
                   "parts": [{"rate": tax.nice_rate(i.tax_rate / share), "amount": f"{each[n]:.2f}"} for _, share, _, each in parts]}
                  for n, i in enumerate(inv.items)],
    }


def snapshot(biz: Business, inv: Invoice) -> dict:
    logo = "data:image/png;base64," + base64.b64encode(biz.logo).decode() if biz.logo else ""
    tax_part = tax_of(inv)
    extra = {"tax": tax_part | {"in_email": biz.email_shows_tax}} if tax_part else {}
    return extra | {
        "number": inv.number, "issue_date": inv.issue_date.isoformat(),
        "due_date": inv.due_date.isoformat() if inv.due_date else "", "notes": inv.notes,
        "total": f"{inv.total:.2f}", "currency": inv.currency,
        "business": {"name": biz.name, "address": biz.address, "email": biz.email, "phone": biz.phone,
                     "upi_id": biz.upi_id, "payment_link": biz.payment_link, "logo": logo},
        "client": {"name": inv.client_name, "email": inv.client_email, "address": inv.client_address},
        "items": [{"description": i.description, "quantity": str(i.quantity), "unit_price": f"{i.unit_price:.2f}",
                   "amount": f"{i.amount:.2f}"} for i in inv.items],
    }


def pdf(snap: dict) -> bytes:
    html = templates.get_template("invoice_pdf.html").render(inv={"currency": "INR"} | snap, qr=qr_data_uri(upi_url(snap)))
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


# --- Proposals -----------------------------------------------------------------------------

def proposal_snapshot(biz: Business, v, inv: Invoice | None, zone: str, day: date) -> dict:
    """Everything a proposal shows. `inv` is an invoice that is never saved: it only carries the items and
    tax, so that a proposal and its invoice are calculated by the same code. An uploaded PDF has none."""
    full = snapshot(biz, inv or Invoice(number="", issue_date=day, notes="", total=v.total, currency=v.currency,
                                        tax_kind="", client_name=v.client_name, client_email=v.client_email, client_address="", items=[]))
    text = {k: v.content.get(k, "") for k in ("template", "intro", "terms")}
    return {k: full[k] for k in ("items", "total", "currency", "tax") if k in full} | text | {
        "title": v.title, "version": v.number, "date": day.isoformat(), "expires_on": v.expires_on.isoformat(), "timezone": zone,
        "business": {k: full["business"][k] for k in ("name", "address", "email", "phone", "logo")},
        "client": {"name": v.client_name, "address": v.content.get("client_address", "")}}


def proposal_pdf(snap: dict) -> bytes:
    return HTML(string=templates.get_template("proposal_pdf.html").render(inv=snap), url_fetcher=_DataOnly()).write_pdf()


def proposal_pdf_name(title: str) -> str:
    words = "-".join("".join(c if c.isalnum() and c.isascii() else " " for c in title).split())
    return f"proposal-{words[:60].strip('-')}.pdf" if words else "proposal.pdf"
