"""Proposals, step by step: make, send, read, answer, book, new versions, and the one draft invoice."""
import io
import json
import threading
from datetime import timedelta
from email import message_from_bytes, policy
from uuid import uuid4

import pikepdf
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app import pdfcheck, render
from app.config import settings
from app.db import system_session, tenant_session
from app.models import Appointment, Business, Invoice, Proposal, ProposalPage, ProposalVersion, Send
from app.sender import drop_expired_proposals, run_account
from app.timeutil import now, today
from conftest import Client, Tenant
from test_appointments import ALWAYS, day, make_shop
from test_tax import item, setup


def soon(n=14):
    return (today() + timedelta(days=n)).isoformat()


def body(**kw):
    return {"title": "New website", "client_name": "Ravi", "client_email": "client@example.org", "expires_on": soon(), "template": "simple",
            "intro": "Thank you for the call.", "terms": "Half now, half at the end.", "items": [item(price="1000.00")], **kw}


def make(t, **kw):
    r = t.http.post("/api/proposals", json={"key": uuid4().hex, "proposal": body(**kw)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def pdf_file(pages=2, change=None, **save) -> bytes:
    pdf, out = pikepdf.new(), io.BytesIO()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(595, 842))
    if change:
        change(pdf)
    pdf.save(out, **save)
    return out.getvalue()


def upload(t, data=None, key=None, name="offer.pdf", **kw):
    fields = {"title": "Kitchen work", "client_name": "Ravi", "client_email": "client@example.org", "total": "2500.00", "expires_on": soon(), **kw}
    return t.http.post("/api/proposals/upload", data={"key": key or uuid4().hex, "proposal": json.dumps(fields)},
                       files={"file": (name, data if data is not None else pdf_file(), "application/pdf")})


def send(t, id, key=None, **kw):
    return t.http.post(f"/api/proposals/{id}/send", json={"key": key or uuid4().hex, "smtp_account_id": str(t.account), **kw})


def get(t, id):
    r = t.http.get(f"/api/proposals/{id}")
    assert r.status_code == 200, r.text
    return r.json()


def out(t, id, **kw) -> str:
    """Send it, let the worker run, and return the private token."""
    r = send(t, id, **kw)
    assert r.status_code == 200, r.text
    run_account(t.account)
    return get(t, id)["url"].split("/p/")[1]


def page(token):
    return Client().get(f"/api/public/proposals/{token}")


def answer(token, what="accept", **kw):
    return Client().post(f"/api/public/proposals/{token}", json={
        "answer": what, **({"name": "Ravi Kumar", "confirmed": True} if what == "accept" else {}), **kw})


def expire(id):
    with system_session() as s:
        for v in s.scalars(select(ProposalVersion).where(ProposalVersion.proposal_id == id)):
            v.expires_at = now() - timedelta(seconds=1)
        s.commit()


def invoices(t):
    with system_session() as s:
        return s.scalars(select(Invoice).where(Invoice.business_id == t.id)).all()


def read_mail(raw):
    return message_from_bytes(raw, policy=policy.default)


# --- 1. Create and upload ------------------------------------------------------------------

@pytest.mark.parametrize("template", ["simple", "letter", "bold"])
@pytest.mark.parametrize("kind", ["none", "tax", "gst"])
def test_templates_with_each_tax(tenant, monkeypatch, template, kind):
    seen = []
    real = render.HTML
    monkeypatch.setattr(render, "HTML", lambda string, **kw: seen.append(string) or real(string=string, **kw))
    setup(tenant, gstin="27ABCDE1234F1Z0")
    extra = {"none": {}, "tax": {"items": [item(price="1000.00", rate="10")]},
             "gst": {"tax_type": "gst", "place_of_supply": "27", "items": [item(price="1000.00", rate="18")]}}[kind]
    id = make(tenant, template=template, title="Fête & <b>co</b>", **extra)
    r = tenant.http.get(f"/api/proposals/{id}/pdf")
    assert r.content.startswith(b"%PDF-") and f'class="{template}"' in seen[0]
    for words in ("Fête &amp; &lt;b&gt;co&lt;/b&gt;", "Thank you for the call.", "Half now, half at the end.", "Asha Studio", "Ravi", "Open until"):
        assert words in seen[0]
    assert get(tenant, id)["total"] == {"none": "1000.00", "tax": "1100.00", "gst": "1180.00"}[kind]
    assert ("CGST" in seen[0]) == (kind == "gst")


def test_logo_is_in_the_copy(tenant):
    from PIL import Image
    raw = io.BytesIO()
    Image.new("RGB", (20, 10), "red").save(raw, "PNG")
    assert tenant.http.post("/api/settings/logo", files={"file": ("l.png", raw.getvalue(), "image/png")}).status_code == 200
    token = out(tenant, make(tenant))
    tenant.http.delete("/api/settings/logo")
    assert page(token).json()["sheet"]["business"]["logo"].startswith("data:image/png")


def test_form_mistakes(tenant):
    def post(**kw):
        return tenant.http.post("/api/proposals", json={"key": uuid4().hex, "proposal": body(**kw)})
    for bad, field in (({"title": " "}, "title"), ({"client_email": "x"}, "client_email"), ({"items": []}, "items"), ({"template": "fancy"}, "template"),
                       ({"expires_on": soon(-1)}, "expires_on"), ({"expires_on": "9999-12-31"}, "expires_on"), ({"expires_on": ""}, "expires_on")):
        r = post(**bad)
        assert r.status_code in (400, 422) and field in r.json()["field"], (bad, r.text)
    assert post(expires_on=soon(0)).status_code == 200


def test_upload(tenant):
    raw = pdf_file()
    id = upload(tenant, raw).json()["id"]
    d = get(tenant, id)
    assert d["total"] == "2500.00" and len(d["pages"]) == 2 and d["pages"][0]["width"] == 1240
    assert tenant.http.get(f"/api/proposals/{id}/pdf").content == raw
    picture = tenant.http.get(f"/api/proposals/{id}/pages/2")
    assert picture.headers["content-type"] == "image/jpeg" and picture.content[:2] == b"\xff\xd8"
    assert tenant.http.get(f"/api/proposals/{id}/pages/3").status_code == 404
    new = pdf_file(1)
    assert tenant.http.post(f"/api/proposals/{id}/file", files={"file": ("b.pdf", new, "application/pdf")}).status_code == 200
    assert len(get(tenant, id)["pages"]) == 1 and tenant.http.get(f"/api/proposals/{id}/pdf").content == new
    r = tenant.http.put(f"/api/proposals/{id}", json={"title": "Kitchen", "client_name": "R", "client_email": "r@example.org", "total": "9.50", "expires_on": soon()})
    assert r.status_code == 200 and get(tenant, id)["total"] == "9.50"
    assert upload(tenant, total="").status_code == 422 and upload(tenant, total=5.5).status_code == 422
    assert upload(tenant, expires_on=soon(-1)).status_code == 400


def _action(where, **action):
    def change(pdf):
        act = pikepdf.Dictionary({f"/{k}": v for k, v in action.items()})
        if where == "open":
            pdf.Root.OpenAction = act
        elif where == "page":
            pdf.pages[1].AA = pikepdf.Dictionary(O=pdf.make_indirect(act))
        else:
            pdf.pages[0].Annots = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 9, 9], A=act)])
    return change


def _attach(pdf):
    pdf.attachments["x.exe"] = b"MZ"


def _names(pdf):
    pdf.Root.Names = pikepdf.Dictionary(JavaScript=pikepdf.Dictionary(Names=[pikepdf.String("a"), pikepdf.Dictionary(S=pikepdf.Name.JavaScript, JS="1")]))


def _form(pdf):
    pdf.Root.AcroForm = pikepdf.Dictionary(XFA=pdf.make_stream(b"<xdp/>"), Fields=[])


JS = {"S": pikepdf.Name.JavaScript, "JS": "app.alert(1)"}


@pytest.mark.parametrize("raw,words", [
    (b"<html><script>1</script></html>", "not a PDF"), (b"", "not a PDF"), (b"%PDF-1.7 and then nothing", "damaged"),
    (b"\x89PNG\r\n\x1a\n%PDF-", "not a PDF"),
    (pdf_file(change=_action("open", **JS)), "scripts"), (pdf_file(change=_action("page", **JS)), "scripts"),
    (pdf_file(change=_action("link", **JS)), "scripts"), (pdf_file(change=_names), "scripts"), (pdf_file(change=_form), "scripts"),
    (pdf_file(change=_action("open", **JS), object_stream_mode=pikepdf.ObjectStreamMode.generate), "scripts"),
    (pdf_file(change=_action("link", S=pikepdf.Name.Launch, F="calc.exe")), "start a program"),
    (pdf_file(change=_action("link", S=pikepdf.Name.SubmitForm, F="http://x.example")), "send data"),
    (pdf_file(change=_attach), "attached files"),
    (pdf_file(encryption=pikepdf.Encryption(owner="a", user="b")), "password"),
    (pdf_file(encryption=pikepdf.Encryption(owner="a", user="")), "password"),
    (pdf_file(0), "no pages"), (pdf_file(31), "31 pages"), (pdf_file() + b"0" * 3 * 1024 * 1024, "3 MB"),
])
def test_bad_files_are_refused(tenant, raw, words):
    r = upload(tenant, raw)
    assert r.status_code == 400 and words in r.json()["message"] and r.json()["field"] == "file", r.text
    assert tenant.http.get("/api/proposals").json()["rows"] == []


def test_harmless_files_are_taken(tenant):
    link = _action("link", S=pikepdf.Name.URI, URI=pikepdf.String("https://example.com"))
    for raw in (pdf_file(change=link), pdf_file(30), render.HTML(string="<h1>Offer</h1>").write_pdf()):
        assert upload(tenant, raw).status_code == 200


def test_a_file_just_under_3_mb_passes_every_limit(tenant):
    def big(pdf):
        import os
        pdf.Root.Extra = pdf.make_stream(os.urandom(3 * 1024 * 1024 - 3000))
    raw = pdf_file(change=big)
    assert 3 * 1024 * 1024 - 3000 < len(raw) <= 3 * 1024 * 1024 and upload(tenant, raw).status_code == 200


def test_slow_or_broken_check_refuses_the_file(tenant, monkeypatch):
    monkeypatch.setattr(pdfcheck, "SECONDS", -4.999)
    r = upload(tenant)
    assert r.status_code == 400 and "could not be read" in r.json()["message"]


def test_the_check_gets_no_secrets(monkeypatch):
    seen = {}
    monkeypatch.setattr(pdfcheck.subprocess, "run", lambda *a, **kw: seen.update(kw) or type("R", (), {"returncode": 1})())
    with pytest.raises(Exception, match="could not be read"):
        pdfcheck.check(b"%PDF-", 30)
    assert set(seen["env"]) == {"PATH", "PYTHONDONTWRITEBYTECODE"}


# --- 2. Email ------------------------------------------------------------------------------

def test_email_has_the_button_and_the_pdf_only_when_chosen(tenant, smtp):
    id = make(tenant)
    token = out(tenant, id, message="Here is the offer.\nCall me.")
    to, raw = smtp.messages[0]
    m = read_mail(raw)
    html, plain = m.get_body(("html",)).get_content(), m.get_body(("plain",)).get_content()
    assert to == "client@example.org" and m["Subject"] == "Proposal: New website"
    assert f'href="http://localhost:3000/p/{token}"' in html and "View proposal" in html
    assert "Here is the offer.\nCall me." in html.replace("\r\n", "\n") and "Call me." in plain and list(m.iter_attachments()) == []
    assert out(tenant, id, attach_pdf=True) == token
    files = list(read_mail(smtp.messages[1][1]).iter_attachments())
    assert [f.get_filename() for f in files] == ["proposal-New-website.pdf"]
    assert files[0].get_content() == Client().get(f"/api/public/proposals/{token}/pdf").content
    assert tenant.usage()["used"] == 2 and len(tenant.ledger("deduct")) == 2
    row = tenant.http.get("/api/emails").json()["rows"][0]
    assert (row["kind"], row["about"], row["about_id"]) == ("proposal", "New website", id)


def test_double_click_sends_once(tenant, smtp):
    id, key = make(tenant), uuid4().hex
    assert send(tenant, id, key).json() == send(tenant, id, key).json()
    assert send(tenant, id).status_code == 409  # another tab
    run_account(tenant.account)
    assert len(smtp.messages) == 1 and tenant.usage()["used"] == 1
    create = uuid4().hex
    ids = {tenant.http.post("/api/proposals", json={"key": create, "proposal": body()}).json()["id"] for _ in range(2)}
    assert len(ids) == 1 and len({upload(tenant, key="k" * 20).json()["id"] for _ in range(2)}) == 1


def test_failed_email_gives_the_credit_back_and_a_draft(tenant, smtp):
    smtp.rcpt_reply["client@example.org"] = b"550 5.1.1 no such user"
    id = make(tenant)
    send(tenant, id)
    token = get(tenant, id)["url"].split("/p/")[1]
    run_account(tenant.account)
    d = get(tenant, id)
    assert d["state"] == "draft" and d["can_edit"] and not d["can_delete"] and d["url"] is None and d["blocked"] == "hard_bounce"
    assert page(token).status_code == 404 and tenant.usage()["used"] == 0
    assert send(tenant, id).status_code == 409


def test_no_email_left_changes_nothing(smtp):
    t = Tenant(port=smtp.port, emails=0)
    id = make(t)
    assert send(t, id).status_code >= 400 and get(t, id)["state"] == "draft"


# --- 3. The client's page ------------------------------------------------------------------

def test_client_page_shows_the_copy_and_changes_nothing(tenant):
    id = make(tenant, items=[item(price="1000.00", rate="10")])
    token = out(tenant, id)
    d = page(token).json()
    assert d["state"] == "sent" and d["can_answer"] and d["sheet"]["total"] == "1100.00" and d["sheet"]["tax"]["tax"] == "100.00"
    assert "client@example.org" not in json.dumps(d)  # the link may be passed on
    pdf = Client().get(f"/api/public/proposals/{token}/pdf")
    assert pdf.content.startswith(b"%PDF-") and "attachment" in pdf.headers["content-disposition"]
    assert get(tenant, id)["state"] == "sent" and page("x" * 32).status_code == 404


def test_accept(tenant, outbox):
    id = make(tenant)
    token = out(tenant, id)
    assert answer(token, name=" ").json()["field"] == "name" and answer(token, confirmed=False).json()["field"] == "confirmed"
    assert get(tenant, id)["state"] == "sent"
    assert answer(token, name="Ravi <b>Kumar</b> http://bad.example").status_code == 200
    d = get(tenant, id)
    assert d["state"] == "accepted" and d["answered_at"] and d["answer_name"] == "Ravi <b>Kumar</b> http://bad.example"
    [(to, subject, words)] = outbox
    assert to == tenant.email and subject == "Proposal accepted: New website" and "INV-0001" in words and f"/app/proposals/{id}" in words
    assert "Kumar" not in words and "bad.example" not in words
    assert tenant.usage()["used"] == 1  # the notice to the business is free
    assert answer(token).status_code == 200 and len(outbox) == 1  # a double tap
    assert answer(token, "decline").status_code == 409
    for change in (lambda: send(tenant, id), lambda: tenant.http.post(f"/api/proposals/{id}/versions"),
                   lambda: tenant.http.put(f"/api/proposals/{id}", json=body()), lambda: tenant.http.delete(f"/api/proposals/{id}")):
        assert change().status_code == 409


def test_decline(tenant, outbox):
    ids = [make(tenant) for _ in range(2)]
    first, second = [out(tenant, i) for i in ids]
    assert answer(first, "decline", reason="Too much. See bad.example").status_code == 200
    assert answer(second, "decline").status_code == 200
    d = get(tenant, ids[0])
    assert d["state"] == "declined" and d["answer_reason"] == "Too much. See bad.example" and d["invoice"] is None
    assert len(outbox) == 2 and "declined" in outbox[0][1] and "bad.example" not in outbox[0][2]
    assert answer(first).status_code == 409 and invoices(tenant) == [] and page(first).json()["state"] == "declined"


def test_answer_cancels_a_resend_that_waits(tenant):
    id = make(tenant)
    token = out(tenant, id)
    send(tenant, id)
    answer(token)
    run_account(tenant.account)
    assert sorted(x.status for x in tenant.sends()) == ["accepted", "cancelled"] and tenant.usage()["used"] == 1


def test_suspended_and_taken_down(tenant, admin):
    id = make(tenant)
    token = out(tenant, id)
    with system_session() as s:
        s.get_one(Business, tenant.id).status = "suspended"
        s.commit()
    assert page(token).json()["can_answer"] is False and answer(token).status_code == 403
    with system_session() as s:
        s.get_one(Business, tenant.id).status = "active"
        s.commit()
    assert Client().post("/api/public/abuse", json={"page_url": f"http://localhost:3000/p/{token}", "reason": "spam"}).status_code == 200
    [report] = admin.get("/api/admin/abuse").json()["rows"]
    assert report["page_kind"] == "proposal"
    assert admin.post(f"/api{report['take_down_url']}", json={"down": True}).status_code == 200
    for r in (page(token), answer(token), Client().get(f"/api/public/proposals/{token}/pdf")):
        assert r.status_code == 404
    assert send(tenant, id).status_code == 409 and get(tenant, id)["taken_down"]


# --- 4. Book a call ------------------------------------------------------------------------

def book(t, token, start, link=None):
    return Client().post(f"/api/public/booking/{link or t.link}", json={"key": uuid4().hex, "service_id": t.service, "start": start.isoformat(),
                         "client_name": "Visitor", "client_email": "v@example.org", "proposal": token})


def test_booking_links_the_appointment(smtp):
    shop = make_shop(smtp.port)
    id = make(shop)
    token = out(shop, id)
    url = page(token).json()["booking"]
    assert url == f"/b/{shop.link}?proposal={token}"
    about = Client().get(f"/api/public/booking/{shop.link}?proposal={token}").json()["proposal"]
    assert about == {"title": "New website", "client_name": "Ravi"}
    assert book(shop, token, day(3)).status_code == 200
    d = get(shop, id)
    assert len(d["appointments"]) == 1 and d["state"] == "sent"  # booking is not an answer
    assert shop.http.get(f"/api/appointments/{d['appointments'][0]['id']}").json()["proposal"] == {"id": id, "title": "New website", "source": "form"}
    answer(token)
    assert page(token).json()["booking"] and book(shop, token, day(4)).status_code == 200  # the next step after accepting
    assert len(get(shop, id)["appointments"]) == 2
    other = out(shop, make(shop))
    answer(other, "decline")
    assert page(other).json()["booking"] is None


def test_booking_hides_when_it_is_not_set_up(tenant, smtp, monkeypatch):
    assert page(out(tenant, make(tenant))).json()["booking"] is None
    shop = make_shop(smtp.port)
    token = out(shop, make(shop))
    service = {"name": "Haircut", "minutes": 60}
    calendar = {"enabled": True, "timezone": "Asia/Kolkata", "smtp_account_id": str(shop.account), "hours": ALWAYS}
    shop.http.put(f"/api/services/{shop.service}", json=service | {"active": False})
    assert page(token).json()["booking"] is None
    shop.http.put(f"/api/services/{shop.service}", json=service)
    assert page(token).json()["booking"]
    monkeypatch.setattr(type(settings()), "captcha_ready", property(lambda _: False))
    assert page(token).json()["booking"] is None
    monkeypatch.undo()
    shop.http.put("/api/calendar", json=calendar | {"enabled": False})
    assert page(token).json()["booking"] is None


def test_booking_with_a_link_of_another_business_is_not_linked(smtp):
    a, b = make_shop(smtp.port), make_shop(smtp.port)
    id = make(a)
    token = out(a, id)
    assert Client().get(f"/api/public/booking/{b.link}?proposal={token}").json()["proposal"] is None
    assert book(b, token, day(3)).status_code == 200
    with system_session() as s:
        assert s.scalars(select(Appointment.proposal_id)).all() == [None]
    assert get(a, id)["appointments"] == []


# --- 5. Status and expiry ------------------------------------------------------------------

def test_expired_proposals_take_no_answer(tenant, outbox):
    id = make(tenant)
    token = out(tenant, id)
    expire(id)
    assert answer(token).status_code == 409 and answer(token, "decline").status_code == 409
    d = page(token).json()
    assert d["state"] == "expired" and not d["can_answer"] and d["booking"] is None and outbox == [] and invoices(tenant) == []
    assert send(tenant, id).status_code == 409
    assert Client().get(f"/api/public/proposals/{token}/pdf").status_code == 200
    lists = {s: [r["id"] for r in tenant.http.get(f"/api/proposals?status={s}").json()["rows"]] for s in ("draft", "sent", "expired", "")}
    assert lists == {"draft": [], "sent": [], "expired": [id], "": [id]}


def test_expiry_is_the_end_of_the_day_where_the_business_is(smtp):
    shop = make_shop(smtp.port)
    shop.http.put("/api/calendar", json={"enabled": True, "timezone": "America/New_York", "smtp_account_id": str(shop.account), "hours": ALWAYS})
    id = make(shop, expires_on="2027-07-10")
    out(shop, id)
    with system_session() as s:
        assert s.scalar(select(ProposalVersion.expires_at)).isoformat() in ("2027-07-11T04:00:00+00:00",)


def test_email_that_waits_too_long_is_not_sent(tenant, smtp):
    first, second = make(tenant), make(tenant, client_email="b@example.org")
    send(tenant, first)
    expire(first)
    run_account(tenant.account)
    send(tenant, second)
    expire(second)
    assert drop_expired_proposals() == 1
    assert smtp.messages == [] and {x.status for x in tenant.sends()} == {"failed"} and tenant.usage()["used"] == 0
    assert get(tenant, first)["state"] == "draft"


def test_old_expiry_date_must_be_changed_before_sending(tenant):
    id = make(tenant)
    with system_session() as s:
        s.scalars(select(ProposalVersion)).one().expires_on = today() - timedelta(days=1)
        s.commit()
    assert send(tenant, id).json()["field"] == "expires_on"


# --- 6. Exact copy and versions ------------------------------------------------------------

def test_sent_copy_never_changes(tenant):
    id = make(tenant)
    token = out(tenant, id)
    before, file = page(token).json(), Client().get(f"/api/public/proposals/{token}/pdf").content
    setup(tenant, name="Other name", tax_name="VAT", currency="USD")
    assert tenant.http.put(f"/api/proposals/{id}", json=body(title="Changed")).status_code == 409
    assert page(token).json() == before and Client().get(f"/api/public/proposals/{token}/pdf").content == file
    assert tenant.http.get(f"/api/proposals/{id}/pdf").content == file


@pytest.mark.parametrize("source", ["form", "pdf"])
def test_new_version_replaces_the_old_link(tenant, source):
    id = make(tenant) if source == "form" else upload(tenant).json()["id"]
    old = out(tenant, id)
    assert tenant.http.post(f"/api/proposals/{id}/versions").status_code == 200
    assert tenant.http.post(f"/api/proposals/{id}/versions").status_code == 200  # twice makes one draft
    change = body(title="Smaller website") if source == "form" else {
        "title": "Smaller website", "client_name": "Ravi", "client_email": "client@example.org", "total": "10.00", "expires_on": soon()}
    assert tenant.http.put(f"/api/proposals/{id}", json=change).status_code == 200
    assert page(old).json()["state"] == "sent" and page(old).json()["sheet"]["title"] != "Smaller website"  # until the new one is sent
    new = out(tenant, id)
    assert new != old and page(new).json()["sheet"]["title"] == "Smaller website"
    assert page(old).json() == {"state": "replaced", "business": {"name": "Asha Studio", "email": tenant.email, "phone": ""}}
    assert answer(old).status_code == 409 and Client().get(f"/api/public/proposals/{old}/pdf").status_code == 404
    assert Client().get(f"/api/public/proposals/{old}/pages/1").status_code == 404
    assert Client().get(f"/api/public/proposals/{new}/pages/1").status_code == (200 if source == "pdf" else 404)
    assert [(v["number"], v["state"]) for v in get(tenant, id)["versions"]] == [(2, "sent"), (1, "replaced")]
    assert tenant.http.get(f"/api/proposals/{id}/pdf?version=1").status_code == 200
    assert answer(new).status_code == 200 and len(tenant.http.get("/api/proposals").json()["rows"]) == 1


def test_first_version_accepted_while_the_second_is_a_draft(tenant):
    id = make(tenant)
    token = out(tenant, id)
    tenant.http.post(f"/api/proposals/{id}/versions")
    assert answer(token).status_code == 200
    assert send(tenant, id).status_code == 409 and tenant.http.put(f"/api/proposals/{id}", json=body()).status_code == 409
    assert get(tenant, id)["state"] == "accepted" and get(tenant, id)["version"] == 1


def test_old_link_opens_again_if_the_new_email_fails(tenant, smtp):
    id = make(tenant)
    old = out(tenant, id)
    tenant.http.post(f"/api/proposals/{id}/versions")
    smtp.rcpt_reply["client@example.org"] = b"550 5.7.1 refused"
    send(tenant, id)
    assert page(old).json()["state"] == "replaced"
    run_account(tenant.account)
    assert page(old).json()["state"] == "sent" and get(tenant, id)["state"] == "draft"


def test_declined_and_expired_can_get_a_new_version_and_drafts_can_go(tenant):
    declined, late, draft = make(tenant), make(tenant), make(tenant)
    answer(out(tenant, declined), "decline")
    out(tenant, late)
    expire(late)
    for id in (declined, late):
        assert tenant.http.post(f"/api/proposals/{id}/versions").status_code == 200 and get(tenant, id)["state"] == "draft"
    assert tenant.http.delete(f"/api/proposals/{late}").json() == {"gone": False} and get(tenant, late)["state"] == "expired"
    assert tenant.http.delete(f"/api/proposals/{draft}").json() == {"gone": True}
    assert tenant.http.get(f"/api/proposals/{draft}").status_code == 404
    assert tenant.http.delete(f"/api/proposals/{late}").status_code == 409
    assert out(tenant, declined)


# --- 7. The draft invoice ------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["none", "tax", "included", "gst", "igst", "reverse"])
def test_invoice_matches_the_proposal(tenant, kind):
    setup(tenant, gstin="27ABCDE1234F1Z0")
    gst = lambda state, **kw: {"tax_type": "gst", "place_of_supply": state, "items": [item(price="99.99", rate="18"), item(price="10.05", rate="5")], **kw}
    extra = {"none": {"items": [item(price="99.99")]}, "tax": {"items": [item(price="99.99", rate="8.875")]},
             "included": {"items": [item(price="99.99", rate="8.875")], "prices_include_tax": True},
             "gst": gst("27"), "igst": gst("29"), "reverse": gst("29", reverse_charge=True)}[kind]
    id = make(tenant, client_address="1 Lake Road", **extra)
    answer(out(tenant, id))
    d = get(tenant, id)
    assert d["invoice"] and not d["invoice_problem"], d["invoice_problem"]
    inv = tenant.http.get(f"/api/invoices/{d['invoice']['id']}").json()
    assert inv["status"] == "draft" and inv["total"] == d["total"] and inv["client_address"] == "1 Lake Road" and not inv["check_tax"]
    assert inv["issue_date"] == today().isoformat() and inv["due_date"] is None and inv["proposal"]["id"] == id
    assert (inv["tax"] or {}).get("parts") == d["sheet"].get("tax", {}).get("parts")
    assert tenant.sends()[-1].kind == "proposal"  # the invoice is not sent by itself


def test_uploaded_proposal_needs_a_tax_check_before_sending(tenant):
    id = upload(tenant).json()["id"]
    answer(out(tenant, id))
    inv = get(tenant, id)["invoice"]
    url = f"/api/invoices/{inv['id']}"
    d = tenant.http.get(url).json()
    assert d["check_tax"] and d["prices_include_tax"] and not d["tax"] and d["total"] == "2500.00" and [(i["description"], i["quantity"]) for i in d["items"]] == [("Kitchen work", "1.000")]
    assert "check the tax" in tenant.send(inv["id"]).json()["message"]
    change = {"client_name": "Ravi", "client_email": "client@example.org", "issue_date": soon(0), "prices_include_tax": True,
              "items": [item(price="2500.00", rate="10")]}
    assert tenant.http.put(url, json=change).status_code == 200
    assert tenant.http.get(url).json()["total"] == "2500.00" and tenant.send(inv["id"]).status_code == 409
    assert tenant.http.post(f"{url}/tax-checked").status_code == 200 and tenant.send(inv["id"]).status_code == 200


def test_two_answers_at_once_make_one_invoice(tenant, outbox):
    id = make(tenant)
    token, codes = out(tenant, id), []
    threads = [threading.Thread(target=lambda w=w: codes.append((w, answer(token, w).status_code))) for w in ["accept", "accept", "decline"] * 2]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    state = get(tenant, id)["state"]
    won = "accept" if state == "accepted" else "decline"
    assert all(code == (200 if w == won else 409) for w, code in codes)
    assert len(invoices(tenant)) == (1 if won == "accept" else 0) and len(outbox) == 1


def test_database_refuses_a_second_invoice_or_acceptance(tenant):
    id = make(tenant)
    answer(out(tenant, id))
    other = tenant.invoice()
    with system_session() as s, pytest.raises(IntegrityError, match="invoices_one_per_proposal"):
        s.execute(text("UPDATE invoices SET proposal_id = :p WHERE id = :i"), {"p": id, "i": other})
    with system_session() as s, pytest.raises(IntegrityError, match="proposal_versions_one_accepted"):
        s.execute(text("INSERT INTO proposal_versions (id, business_id, proposal_id, number, status, title, client_name, client_email, total, currency, "
                       "expires_on, expires_at, content, snapshot, pdf, sha256, answered_at, answer_name, answer_reason, public_token) "
                       "SELECT gen_random_uuid(), business_id, proposal_id, 2, status, title, client_name, client_email, total, currency, expires_on, "
                       "expires_at, content, snapshot, pdf, sha256, answered_at, answer_name, answer_reason, 'z' FROM proposal_versions"))


def test_acceptance_counts_even_if_the_invoice_cannot_be_made(tenant, outbox):
    setup(tenant, gstin="27ABCDE1234F1Z0")
    id = make(tenant, tax_type="gst", place_of_supply="27", items=[item(rate="18")])
    token = out(tenant, id)
    setup(tenant, gstin="", default_tax="tax")
    assert answer(token).status_code == 200
    d = get(tenant, id)
    assert d["state"] == "accepted" and "GSTIN" in d["invoice_problem"] and d["invoice"] is None and "could not be made" in outbox[0][2]
    assert tenant.http.post(f"/api/proposals/{id}/invoice").status_code == 400
    setup(tenant, gstin="27ABCDE1234F1Z0")
    made = tenant.http.post(f"/api/proposals/{id}/invoice").json()["id"]
    assert tenant.http.post(f"/api/proposals/{id}/invoice").json()["id"] == made and get(tenant, id)["invoice_problem"] == ""
    assert tenant.http.get(f"/api/invoices/{made}").json()["number"].endswith("/0001")  # the failed try used no number


def test_deleted_draft_can_be_made_again(tenant):
    id = make(tenant)
    assert tenant.http.post(f"/api/proposals/{id}/invoice").status_code == 409
    answer(out(tenant, id))
    first = get(tenant, id)["invoice"]["id"]
    assert tenant.http.delete(f"/api/invoices/{first}").status_code == 200 and get(tenant, id)["invoice"] is None
    assert tenant.http.post(f"/api/proposals/{id}/invoice").status_code == 200 and len(invoices(tenant)) == 1


def test_invoice_keeps_the_agreed_currency_and_tax_name(tenant):
    setup(tenant, currency="USD", tax_name="Sales tax")
    id = make(tenant, items=[item(price="100.00", rate="10")])
    token = out(tenant, id)
    setup(tenant, currency="EUR", tax_name="VAT")
    answer(token)
    url = f"/api/invoices/{get(tenant, id)['invoice']['id']}"
    inv = tenant.http.get(url).json()
    assert (inv["currency"], inv["tax"]["parts"][0]["name"], inv["total"]) == ("USD", "Sales tax", "110.00")
    tenant.http.put(url, json={"client_name": "R", "client_email": "r@example.org", "issue_date": soon(0), "items": [item()]})
    assert tenant.http.get(url).json()["currency"] == "USD"


# --- 8. Separate data ----------------------------------------------------------------------

def test_other_businesses_cannot_reach_a_proposal(smtp):
    a, b = Tenant(port=smtp.port), Tenant(port=smtp.port)
    form, file, done = make(a), upload(a).json()["id"], make(a)
    answer(out(a, done))
    invoice = get(a, done)["invoice"]["id"]
    tries = [("GET", f"/{form}", {}), ("PUT", f"/{form}", {"json": body()}), ("GET", f"/{form}/pdf", {}), ("GET", f"/{file}/pages/1", {}),
             ("POST", f"/{file}/file", {"files": {"file": ("a.pdf", pdf_file(), "application/pdf")}}), ("POST", f"/{form}/versions", {}),
             ("POST", f"/{done}/invoice", {}), ("POST", f"/{form}/send", {"json": {"key": uuid4().hex, "smtp_account_id": str(b.account)}}),
             ("DELETE", f"/{form}", {})]
    for method, url, kw in tries:
        assert b.http.request(method, f"/api/proposals{url}", **kw).status_code == 404, (method, url)
        assert Client().request(method, f"/api/proposals{url}", **kw).status_code == 401, (method, url)
    assert b.http.post(f"/api/invoices/{invoice}/tax-checked").status_code == 404
    assert b.http.get("/api/proposals").json()["rows"] == [] and len(a.http.get("/api/proposals").json()["rows"]) == 3
    mine = make(b)
    r = b.http.post(f"/api/proposals/{mine}/send", json={"key": uuid4().hex, "smtp_account_id": str(a.account)})
    assert r.status_code == 404
    with tenant_session(b.id) as s:
        assert {p.business_id for p in s.scalars(select(Proposal))} == {b.id} and s.scalars(select(ProposalPage)).all() == []
        assert s.execute(text("UPDATE proposal_versions SET title = 'x' WHERE proposal_id = :p"), {"p": form}).rowcount == 0
    with tenant_session(b.id) as s, pytest.raises(DBAPIError, match="row-level security"):
        s.execute(text("INSERT INTO proposals (id, business_id, source, invoice_problem) VALUES (gen_random_uuid(), :a, 'form', '')"), {"a": a.id})
    with system_session() as s, pytest.raises(IntegrityError):  # the database keeps links inside one business
        s.execute(text("UPDATE invoices SET proposal_id = :p WHERE id = :i"), {"p": mine, "i": invoice})


def test_search(tenant):
    a, b = make(tenant, title="Garden 100%"), make(tenant, client_name="Zoya")
    find = lambda q: [r["id"] for r in tenant.http.get("/api/proposals", params={"q": q}).json()["rows"]]
    assert find("100%") == [a] and find("zoya") == [b] and len(find("")) == 2 and find("nothing") == []
