from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from .. import activity, ledger, proposals, render, sender
from ..config import limits, settings
from ..db import system_session
from ..errors import Problem
from ..invoicing import once
from ..messages import proposal_url
from ..models import Appointment, Business, Proposal, ProposalPage, ProposalVersion, Send, Suppression
from ..proposals import FormIn, PdfIn
from ..tasks import send_account, system_email
from ..timeutil import now
from .appointments import booking_url
from .business import Key, like, send_row
from .common import BusinessId, TenantDb, client_ip, find, page, rate_limit, start_task

router = APIRouter()


def _read(model, raw):
    """Check fields that did not come as a plain JSON body, with the same errors."""
    try:
        return model.model_validate_json(raw) if isinstance(raw, str) else model.model_validate(raw)
    except ValidationError as e:
        raise RequestValidationError(e.errors())


def _file(business_id: UUID, file: UploadFile) -> tuple[bytes, list[dict]]:
    rate_limit("proposal-pdf", str(business_id), 40, 3600)
    raw = file.file.read(limits()["proposal_pdf_mb"] * 1024 * 1024 + 1)
    return raw, proposals.check_pdf(raw)


def _row(v: ProposalVersion) -> dict:
    return {"id": v.proposal_id, "version": v.number, "title": v.title, "client_name": v.client_name, "client_email": v.client_email,
            "total": v.total, "currency": v.currency, "expires_on": v.expires_on, "state": proposals.state(v),
            "answered_at": v.answered_at, "taken_down": v.taken_down_at is not None}


@router.get("/proposals")
def proposal_list(s: TenantDb, q: str = "", status: str = "", p: int = 1):
    """One row for each proposal: the accepted version, or else the newest."""
    shown = select(ProposalVersion.id).ext(distinct_on(ProposalVersion.proposal_id)).order_by(
        ProposalVersion.proposal_id, case((ProposalVersion.status == "accepted", 0), else_=1), ProposalVersion.number.desc())
    query = select(ProposalVersion).where(ProposalVersion.id.in_(shown)).order_by(ProposalVersion.created_at.desc(), ProposalVersion.id)
    if status in ("draft", "accepted", "declined"):
        query = query.where(ProposalVersion.status == status)
    elif status == "sent":
        query = query.where(ProposalVersion.status == "sent", ProposalVersion.expires_at > now())
    elif status == "expired":
        query = query.where(ProposalVersion.status == "sent", ProposalVersion.expires_at <= now())
    if q.strip():
        query = query.where(or_(*(c.ilike(like(q)) for c in (ProposalVersion.title, ProposalVersion.client_name, ProposalVersion.client_email))))
    rows, more = page(s, query, p)
    return {"rows": [_row(v) for v, in rows], "more": more}


class CreateProposal(BaseModel):
    key: Key
    proposal: FormIn


@router.post("/proposals")
def create(data: CreateProposal, s: TenantDb, business_id: BusinessId):
    result = once(s, business_id, data.key, lambda: {
        "id": str(proposals.create(s, s.get_one(Business, business_id), data.proposal).id)})
    s.commit()
    return result


@router.post("/proposals/upload")
def upload(s: TenantDb, business_id: BusinessId, file: Annotated[UploadFile, File()],
           key: Annotated[str, Form(min_length=8, max_length=80)], proposal: Annotated[str, Form(max_length=5000)]):
    data, checked = _read(PdfIn, proposal), _file(business_id, file)
    result = once(s, business_id, key, lambda: {
        "id": str(proposals.create(s, s.get_one(Business, business_id), data, checked).id)})
    s.commit()
    return result


@router.get("/proposals/{id}")
def get(id: UUID, s: TenantDb, business_id: BusinessId):
    p, biz = find(s, Proposal, id), s.get_one(Business, business_id)
    every, newest = proposals.versions(s, p), proposals.newest_sent(s, id)
    v = next((x for x in every if x.status == "accepted"), every[0])
    accepted, problem = v.status == "accepted", ""
    if v.status == "draft":
        try:
            snap = proposals.sheet(s, biz, v, p.source)
        except Problem as e:  # the settings changed, so this draft needs an edit first
            snap, problem = None, e.message
    else:
        snap = v.snapshot
    sends = s.scalars(select(Send).where(Send.proposal_version_id.in_([x.id for x in every])).order_by(Send.created_at.desc(), Send.id)).all()
    numbers, inv = {x.id: x.number for x in every}, proposals.invoice_of(s, id)
    return _row(v) | {
        "source": p.source, "content": v.content, "sheet": snap, "problem": problem, "pages": _pages(s, v), "booking": booking_url(s, biz),
        "can_edit": v.status == "draft", "can_send": proposals.state(v) in ("draft", "sent") and not v.taken_down_at,
        "can_version": not accepted and v.status != "draft",
        "can_delete": v.status == "draft" and not any(x.proposal_version_id == v.id for x in sends),
        "answer_name": v.answer_name, "answer_reason": v.answer_reason,
        "url": proposal_url(v) if proposals.state(v) in ("sent", "accepted") and not v.taken_down_at else None,
        "versions": [{"number": x.number, "state": proposals.state(x, newest), "total": x.total, "currency": x.currency,
                      "expires_on": x.expires_on, "answered_at": x.answered_at, "answer_name": x.answer_name,
                      "answer_reason": x.answer_reason} for x in every],
        "invoice": {"id": inv.id, "number": inv.number, "check_tax": inv.check_tax, "status": inv.status} if inv else None,
        "invoice_problem": p.invoice_problem,
        "appointments": [{"id": a.id, "service": a.service_name, "starts_at": a.starts_at, "status": a.status} for a in s.scalars(
            select(Appointment).where(Appointment.proposal_id == id).order_by(Appointment.starts_at))],
        "timezone": proposals.zone_of(s, business_id),
        "sends": [send_row(x, x.proposal_version.title) | {"version": numbers[x.proposal_version_id]} for x in sends],
        "blocked": s.scalar(select(Suppression.reason).where(Suppression.email == v.client_email))}


def _pages(s, v: ProposalVersion) -> list[dict]:
    return [{"width": w, "height": h} for w, h in s.execute(select(ProposalPage.width, ProposalPage.height).where(
        ProposalPage.version_id == v.id).order_by(ProposalPage.number))]


def _change(s, business_id: UUID, id: UUID) -> tuple[Business, Proposal]:
    return ledger.lock_business(s, business_id), find(s, Proposal, id)


@router.put("/proposals/{id}")
def update(id: UUID, data: Annotated[dict, Body()], s: TenantDb, business_id: BusinessId):
    biz, p = _change(s, business_id, id)
    proposals.update(s, biz, p, _read(proposals.SHAPE[p.source], data))
    s.commit()
    return {"ok": True}


@router.post("/proposals/{id}/file")
def replace_file(id: UUID, s: TenantDb, business_id: BusinessId, file: Annotated[UploadFile, File()]):
    find(s, Proposal, id)
    checked = _file(business_id, file)
    _, p = _change(s, business_id, id)
    proposals.replace_file(s, p, checked)
    s.commit()
    return {"ok": True}


@router.post("/proposals/{id}/versions")
def new_version(id: UUID, s: TenantDb, business_id: BusinessId):
    proposals.new_version(s, *_change(s, business_id, id))
    s.commit()
    return {"ok": True}


@router.delete("/proposals/{id}")
def delete(id: UUID, s: TenantDb, business_id: BusinessId):
    gone = proposals.delete(s, _change(s, business_id, id)[1])
    s.commit()
    return {"gone": gone}


class SendProposal(BaseModel):
    key: Key
    smtp_account_id: UUID
    message: str = Field(default="", max_length=1000)
    attach_pdf: bool = False


@router.post("/proposals/{id}/send")
def send(id: UUID, data: SendProposal, s: TenantDb, business_id: BusinessId):
    p = find(s, Proposal, id)

    def make():
        batch = proposals.queue(s, s.get_one(Business, business_id), sender.usable_account(s, data.smtp_account_id), p,
                                data.message, data.attach_pdf)
        activity.record(s, "customer", "Emails queued", "1 proposal", business_id)
        return {"batch_id": str(batch.id)}
    result = once(s, business_id, data.key, make)
    s.commit()
    start_task(send_account, str(data.smtp_account_id))
    return result


@router.post("/proposals/{id}/invoice")
def invoice(id: UUID, s: TenantDb, business_id: BusinessId):
    """Only needed when the invoice could not be made at once, or its draft was deleted."""
    inv = proposals.make_invoice(s, *_change(s, business_id, id))
    s.commit()
    return {"id": inv.id}


def _pick(s, id: UUID, version: int) -> ProposalVersion:
    every = proposals.versions(s, find(s, Proposal, id))
    v = next((x for x in every if x.number == version), None) if version else every[0]
    if not v:
        raise Problem("Not found.", 404)
    return v


def _pdf(data: bytes, title: str, how: str) -> Response:
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{how}; filename="{render.proposal_pdf_name(title)}"'})


def _picture(s, v: ProposalVersion, n: int) -> Response:
    image = s.scalar(select(ProposalPage.image).where(ProposalPage.version_id == v.id, ProposalPage.number == n))
    if not image:
        raise Problem("Not found.", 404)
    return Response(image, media_type="image/jpeg")


@router.get("/proposals/{id}/pdf")
def pdf(id: UUID, s: TenantDb, business_id: BusinessId, version: int = 0):
    """The exact file that was sent. For a draft made in DakFlow, a preview made now."""
    v = _pick(s, id, version)
    source = s.get_one(Proposal, id).source
    data = v.pdf if v.status != "draft" or source == "pdf" else render.proposal_pdf(
        proposals.sheet(s, s.get_one(Business, business_id), v, source))
    return _pdf(data, v.title, "attachment" if source == "pdf" else "inline")


@router.get("/proposals/{id}/pages/{n}")
def picture(id: UUID, n: int, s: TenantDb, version: int = 0):
    return _picture(s, _pick(s, id, version), n)


# --- The client's page ----------------------------------------------------------------------

def _shown(s, token: str) -> tuple[ProposalVersion, Business, str]:
    v = s.scalar(select(ProposalVersion).where(ProposalVersion.public_token == token))
    if not v or v.status == "draft" or v.taken_down_at:
        raise Problem("This proposal is not available.", 404)
    return v, s.get_one(Business, v.business_id), proposals.state(v, proposals.newest_sent(s, v.proposal_id))


@router.get("/public/proposals/{token}")
def public_page(token: str, request: Request):
    """Opening the page changes nothing, because mail apps open links by themselves."""
    rate_limit("proposal-view", client_ip(request), 120, 60)
    with system_session() as s:
        v, biz, is_now = _shown(s, token)
        if is_now == "replaced":
            return {"state": is_now, "business": {k: v.snapshot["business"][k] for k in ("name", "email", "phone")}}
        booking = booking_url(s, biz) if is_now in ("sent", "accepted") else None
        return {"state": is_now, "source": s.get_one(Proposal, v.proposal_id).source, "sheet": v.snapshot, "pages": _pages(s, v),
                "can_answer": is_now == "sent" and biz.status == "active", "answered_at": v.answered_at,
                "booking": f"/b/{booking.rsplit('/', 1)[1]}?proposal={token}" if booking else None}


def _still_shown(s, token: str, request: Request) -> ProposalVersion:
    rate_limit("proposal-file", client_ip(request), 300, 60)
    v, _, is_now = _shown(s, token)
    if is_now == "replaced":
        raise Problem(proposals.CLOSED["replaced"], 404)
    return v


@router.get("/public/proposals/{token}/pdf")
def public_pdf(token: str, request: Request):
    with system_session() as s:
        v = _still_shown(s, token, request)
        return _pdf(v.pdf, v.title, "attachment")


@router.get("/public/proposals/{token}/pages/{n}")
def public_picture(token: str, n: int, request: Request):
    with system_session() as s:
        return _picture(s, _still_shown(s, token, request), n)


class AnswerIn(BaseModel):
    answer: Literal["accept", "decline"]
    name: str = Field(default="", max_length=120)
    confirmed: bool = False
    reason: str = Field(default="", max_length=1000)


@router.post("/public/proposals/{token}")
def answer(token: str, data: AnswerIn, request: Request):
    rate_limit("proposal-answer", client_ip(request), 30, 3600)
    rate_limit("proposal-one", token, 20, 86400)
    accept = data.answer == "accept"
    if accept and not data.name.strip():
        raise Problem("Type your name to accept.", field="name")
    if accept and not data.confirmed:
        raise Problem("Tick the box to confirm that you accept.", field="confirmed")
    with system_session() as s:
        v, biz, _ = _shown(s, token)
        biz = ledger.lock_business(s, biz.id)
        if biz.status != "active":
            raise Problem("Contact the business about this proposal.", 403)
        new = proposals.answer(s, biz, v, accept, data.name if accept else "", "" if accept else data.reason)
        inv = proposals.invoice_of(s, v.proposal_id) if accept else None
        mail = _notice(v, biz, accept, inv.number if inv else "", inv.check_tax if inv else False)
        s.commit()
    if new:
        start_task(system_email, *mail)
    return {"ok": True}


def _notice(v: ProposalVersion, biz: Business, accept: bool, number: str, check_tax: bool) -> tuple[str, str, str]:
    """Tells the business. It has only words that the business wrote itself, never what the visitor typed."""
    if not accept:
        more = "If the client gave a reason, you can read it in DakFlow."
    elif number:
        more = f"Invoice {number} is ready as a draft. " + ("Check the tax before you send it." if check_tax else "Check it before you send it.")
    else:
        more = "The draft invoice could not be made. Open the proposal to see why."
    word = "accepted" if accept else "declined"
    return (biz.email, f"Proposal {word}: {v.title}",
            f"Hello {biz.name},\n\n{v.client_name} {word} your proposal “{v.title}” for {render.money(v.total, v.currency)}.\n\n{more}\n\n"
            f"Open it: {settings().public_url}/app/proposals/{v.proposal_id}\n")
