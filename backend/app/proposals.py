"""Proposals: made in DakFlow or uploaded as a PDF, sent with a private link, and answered online.

A version is frozen when it is sent. A change makes the next version, and sending that one closes the old link.
An accepted proposal makes one draft invoice; the database refuses a second one.
"""
import hashlib
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select

from . import activity, invoicing, pdfcheck, render, sender, tax
from .config import limits
from .errors import Problem
from .invoicing import Email, InvoiceIn, ItemIn
from .models import (Batch, Business, Calendar, Invoice, Proposal, ProposalPage, ProposalVersion, Send, SmtpAccount)
from .timeutil import now

Template = Literal["simple", "letter", "bold"]


class Common(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    client_name: str = Field(min_length=1, max_length=200)
    client_email: Email
    expires_on: date

    @field_validator("title", "client_name", mode="before")
    @classmethod
    def one_line(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class FormIn(Common):
    template: Template = "simple"
    intro: str = Field(default="", max_length=5000)
    terms: str = Field(default="", max_length=10000)
    client_address: str = Field(default="", max_length=600)
    # The same item and tax fields as an invoice.
    items: list[ItemIn] = Field(min_length=1, max_length=100)
    tax_type: Literal["", "tax", "gst"] = ""
    client_tax_id: str = Field(default="", max_length=40)
    place_of_supply: str = Field(default="", max_length=60)
    reverse_charge: bool = False
    prices_include_tax: bool = False

    _place = field_validator("place_of_supply")(lambda v: tax.read_state(v))


class PdfIn(Common):
    total: Decimal = Field(ge=0, max_digits=11, decimal_places=2)
    _total = field_validator("total", mode="before")(ItemIn.no_floats.__func__)


SHAPE = {"form": FormIn, "pdf": PdfIn}


def zone_of(s, business_id: UUID) -> str:
    return s.scalar(select(Calendar.timezone).where(Calendar.business_id == business_id)) or "Asia/Kolkata"


def _today(zone: str) -> date:
    return now().astimezone(ZoneInfo(zone)).date()


def _check_expiry(day: date, zone: str) -> None:
    if not _today(zone) <= day <= _today(zone) + timedelta(days=5 * 366):
        raise Problem("Choose an expiry date from today on, within five years.", field="expires_on")


def as_invoice(v: ProposalVersion, source: str, day: date) -> InvoiceIn:
    """The invoice this version stands for. An uploaded PDF is one line with its title and total."""
    c = v.content
    common = {"client_name": v.client_name, "client_email": v.client_email, "issue_date": day}
    if source == "pdf":
        return InvoiceIn(**common, items=[{"description": v.title, "quantity": "1", "unit_price": f"{v.total:.2f}"}])
    return InvoiceIn(**common, **{k: c[k] for k in ("client_address", "items", "tax_type", "client_tax_id", "place_of_supply",
                                                    "reverse_charge", "prices_include_tax")})


def sheet(s, biz: Business, v: ProposalVersion, source: str) -> dict:
    """What a draft looks like with today's settings."""
    zone = zone_of(s, biz.id)
    day = _today(zone)
    if source == "pdf":
        return render.proposal_snapshot(biz, v, None, zone, day)
    data = as_invoice(v, source, day)
    inv = Invoice(business_id=biz.id, number="")  # never added to the database
    invoicing.fill(inv, data, biz, tax.work_out(biz, data))
    return render.proposal_snapshot(biz, v, inv, zone, day)


def _write(s, biz: Business, v: ProposalVersion, data: Common, source: str) -> None:
    _check_expiry(data.expires_on, zone_of(s, biz.id))
    v.title, v.client_name, v.client_email, v.expires_on = data.title, data.client_name, data.client_email, data.expires_on
    v.content, v.currency = data.model_dump(mode="json"), biz.currency
    if source == "pdf":
        v.total = data.total
    else:
        # Keep the chosen kind of tax, so a later change of the default cannot change a sent proposal's invoice.
        v.content["tax_type"] = data.tax_type or biz.default_tax
        v.total = tax.work_out(biz, as_invoice(v, source, data.expires_on)).total


def _set_file(s, v: ProposalVersion, raw: bytes, pages: list[dict]) -> None:
    """`pages` comes from pdfcheck.check, which must run before the business is locked, because it is slow."""
    v.pdf, v.sha256 = raw, hashlib.sha256(raw).hexdigest()
    for old in s.scalars(select(ProposalPage).where(ProposalPage.version_id == v.id)):
        s.delete(old)
    s.flush()
    s.add_all(ProposalPage(version_id=v.id, number=n, business_id=v.business_id, **p) for n, p in enumerate(pages, 1))


def check_pdf(raw: bytes) -> list[dict]:
    most = limits()["proposal_pdf_mb"]
    if len(raw) > most * 1024 * 1024:
        raise Problem(f"The PDF must be {most} MB or smaller.", field="file")
    return pdfcheck.check(raw, limits()["proposal_pdf_pages"])


def _new_version(business_id: UUID, proposal_id: UUID, number: int) -> ProposalVersion:
    return ProposalVersion(id=uuid4(), business_id=business_id, proposal_id=proposal_id, number=number,
                           public_token=secrets.token_urlsafe(24))


def create(s, biz: Business, data: Common, file: tuple[bytes, list[dict]] | None = None) -> Proposal:
    """The business must be locked, as for everything below that changes a proposal."""
    p = Proposal(id=uuid4(), business_id=biz.id, source="pdf" if file else "form")
    s.add(p)
    s.flush()
    v = _new_version(biz.id, p.id, 1)
    _write(s, biz, v, data, p.source)
    s.add(v)
    s.flush()
    if file:
        _set_file(s, v, *file)
    return p


def versions(s, p: Proposal) -> list[ProposalVersion]:
    """Newest first."""
    return list(s.scalars(select(ProposalVersion).where(ProposalVersion.proposal_id == p.id)
                          .order_by(ProposalVersion.number.desc()).execution_options(populate_existing=True)))


def _not_accepted(all_versions) -> None:
    if any(v.status == "accepted" for v in all_versions):
        raise Problem("The client accepted this proposal, so it cannot be changed or sent again.", 409)


def draft_of(s, p: Proposal) -> ProposalVersion:
    every = versions(s, p)
    _not_accepted(every)
    if every[0].status != "draft":
        raise Problem("This version was already sent, so it cannot be changed. Make a new version instead.", 409)
    return every[0]


def update(s, biz: Business, p: Proposal, data: Common) -> None:
    _write(s, biz, draft_of(s, p), data, p.source)


def replace_file(s, p: Proposal, file: tuple[bytes, list[dict]]) -> None:
    if p.source != "pdf":
        raise Problem("This proposal was made in DakFlow, so it has no file to replace.", 409)
    _set_file(s, draft_of(s, p), *file)


def new_version(s, biz: Business, p: Proposal) -> ProposalVersion:
    """A draft that starts as a copy of the newest version. The sent one stays as it is."""
    every = versions(s, p)
    _not_accepted(every)
    last = every[0]
    if last.status == "draft":
        return last
    v = _new_version(biz.id, p.id, last.number + 1)
    for k in ("title", "client_name", "client_email", "total", "currency", "expires_on", "content"):
        setattr(v, k, getattr(last, k))
    zone = zone_of(s, biz.id)
    v.expires_on = max(v.expires_on, _today(zone))
    s.add(v)
    s.flush()
    if p.source == "pdf":
        _set_file(s, v, last.pdf, [{"width": x.width, "height": x.height, "image": x.image} for x in s.scalars(
            select(ProposalPage).where(ProposalPage.version_id == last.id).order_by(ProposalPage.number))])
    return v


def delete(s, p: Proposal) -> bool:
    """Deletes a draft that was never emailed. Returns True if nothing of the proposal is left."""
    v = draft_of(s, p)
    if s.scalar(select(Send.id).where(Send.proposal_version_id == v.id).limit(1)):
        raise Problem("Only drafts that were never sent can be deleted.", 409)
    s.delete(v)
    s.flush()
    if v.number > 1:
        return False
    s.delete(p)
    return True


# --- Sending -------------------------------------------------------------------------------

def _freeze(s, biz: Business, v: ProposalVersion, source: str) -> None:
    zone = zone_of(s, biz.id)
    _check_expiry(v.expires_on, zone)
    v.expires_at = datetime.combine(v.expires_on + timedelta(days=1), datetime.min.time(), ZoneInfo(zone))
    v.currency = biz.currency
    v.snapshot = sheet(s, biz, v, source)
    v.total = Decimal(v.snapshot["total"])
    if source == "form":
        v.pdf = render.proposal_pdf(v.snapshot)
        v.sha256 = hashlib.sha256(v.pdf).hexdigest()


def queue(s, biz: Business, account: SmtpAccount, p: Proposal, message: str, attach_pdf: bool) -> Batch:
    """Email the newest version. Its page opens now, and the page of an older version closes."""
    if biz.status != "active":
        raise Problem("Your account is suspended. Contact us.", 403)
    every = versions(s, p)
    _not_accepted(every)
    v = every[0]
    if v.taken_down_at:
        raise Problem("This proposal was taken down and cannot be sent.", 409)
    if s.scalar(select(Send.id).where(Send.proposal_version_id == v.id, Send.status.in_(["queued", "sending", "unknown"])).limit(1)):
        raise Problem("This proposal is already being sent, or has an unclear result.", 409)
    if state(v) in ("declined", "expired"):
        raise Problem("This version is closed. Make a new version to send it again.", 409)
    blocked = sender.blocked_emails(s, biz.id, [v.client_email]).get(v.client_email)
    if blocked:
        why = "opted out of your emails" if blocked == "opt_out" else "bounced before"
        raise Problem(f"{v.client_email} {why}, so this proposal cannot be emailed.", 409)
    if v.status == "draft":
        _freeze(s, biz, v, p.source)
        v.status = "sent"
    return sender.queue(s, account, [{"kind": "proposal", "proposal_version_id": v.id, "to_email": v.client_email,
                                      "message": message.strip(), "attach_pdf": attach_pdf}])


# --- The answer ----------------------------------------------------------------------------

def state(v: ProposalVersion, newest_sent: int = 0) -> str:
    """draft, sent, accepted, declined, expired or replaced. `newest_sent` is the highest number that was sent."""
    if newest_sent > v.number and v.status != "draft":
        return "replaced"
    return "expired" if v.status == "sent" and v.expires_at <= now() else v.status


def newest_sent(s, proposal_id: UUID) -> int:
    return s.scalar(select(ProposalVersion.number).where(ProposalVersion.proposal_id == proposal_id, ProposalVersion.status != "draft")
                    .order_by(ProposalVersion.number.desc()).limit(1)) or 0


CLOSED = {"expired": "This proposal has expired, so it can no longer be answered.",
          "replaced": "This proposal was replaced by a newer version.",
          "accepted": "This proposal was already accepted.", "declined": "This proposal was already declined."}


def answer(s, biz: Business, v: ProposalVersion, accept: bool, name: str, reason: str) -> bool:
    """Saves the first answer. Returns False if the same answer was already there, such as after a double tap."""
    s.refresh(v)
    is_now, wanted = state(v, newest_sent(s, v.proposal_id)), "accepted" if accept else "declined"
    if is_now == wanted:
        return False
    if is_now != "sent":
        raise Problem(CLOSED.get(is_now, "This proposal is not available."), 409)
    v.status, v.answered_at, v.answer_name, v.answer_reason = wanted, now(), name.strip(), reason.strip()
    for x in s.scalars(select(Send).where(Send.proposal_version_id == v.id, Send.status == "queued").with_for_update()):
        sender.finish(s, x, "cancelled", response="The client already answered")
    s.flush()
    activity.record(s, "visitor", f"Proposal {wanted}", "", biz.id)
    if accept:
        p = s.get_one(Proposal, v.proposal_id)
        try:
            make_invoice(s, biz, p)
        except Problem as e:  # the client's answer counts, whatever is wrong with the settings
            p.invoice_problem = e.message
    return True


CHANGED = "Your tax settings changed after you sent this proposal, so the invoice would not match what the client accepted. Create the invoice yourself."


def make_invoice(s, biz: Business, p: Proposal) -> Invoice:
    """The one draft invoice of an accepted proposal."""
    made = invoice_of(s, p.id)
    if made:
        return made
    v = next((v for v in versions(s, p) if v.status == "accepted"), None)
    if not v:
        raise Problem("The client has not accepted this proposal.", 409)
    try:
        data = as_invoice(v, p.source, _today(zone_of(s, biz.id)))
    except ValidationError as e:
        raise Problem(invoicing.explain(e.errors()[0]))
    with s.begin_nested():
        inv = invoicing.create(s, biz, data, proposal_id=p.id, currency=v.currency, check_tax=p.source == "pdf")
        agreed, new = v.snapshot.get("tax"), render.tax_of(inv)
        sums = lambda t: t and (t["taxable"], t["tax"], t["reverse_charge"], [x["amount"] for x in t["parts"]])
        if inv.total != v.total or sums(agreed) != sums(new):
            raise Problem(CHANGED, 409)
        if inv.tax_kind == "tax":
            inv.tax_name = agreed["parts"][0]["name"]
        s.flush()
    p.invoice_problem = ""
    return inv


def invoice_of(s, proposal_id: UUID) -> Invoice | None:
    return s.scalar(select(Invoice).where(Invoice.proposal_id == proposal_id))
