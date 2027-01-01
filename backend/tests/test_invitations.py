import io
from datetime import timedelta
from email import message_from_bytes, policy
from uuid import uuid4

import pytest
from PIL import Image

from app.db import system_session
from app.models import Invitation
from app.sender import run_account
from app.timeutil import now
from conftest import Client, Tenant


def create(t, **kw):
    body = {"title": "Studio opening", "starts_at": (now() + timedelta(days=20)).isoformat(), "place": "Baner, Pune",
            "message": "Come and see us", **kw}
    r = t.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": body})
    assert r.status_code == 200, r.text
    id = r.json()["id"]
    return id, t.http.get(f"/api/invitations/{id}").json()["url"].split("/v/")[1]


def answer(token, contact="9876543210", answer="yes", guests=2, http=None, **kw):
    return (http or Client()).post(f"/api/public/invitations/{token}/rsvp", json={
        "name": "Meera", "contact": contact, "answer": answer, "guests": guests, **kw})


def mail(t, id, emails, key=None):
    return t.http.post(f"/api/invitations/{id}/send", json={"key": key or uuid4().hex, "smtp_account_id": str(t.account), "emails": emails})


def test_reply_counts_and_same_person_replaces_reply(tenant):
    id, token = create(tenant)
    assert answer(token).status_code == 200
    assert answer(token, "+91 98765 43210", "yes", 4).status_code == 200  # the same phone
    assert answer(token, "a@Example.org", "no", 3).status_code == 200
    assert answer(token, "b@example.org", "maybe", 1).status_code == 200
    g = tenant.http.get(f"/api/invitations/{id}/guests").json()
    assert g["totals"] == {"yes": 1, "maybe": 1, "no": 1, "coming": 4} and len(g["rows"]) == 3
    for bad in ("12", "not an email@", "abc"):
        assert answer(token, bad).status_code == 422
    assert answer(token, guests=0).status_code == 422 and answer(token, answer="sure").status_code == 422


def test_guest_list_is_for_the_host_only(tenant):
    id, token = create(tenant)
    answer(token)
    page = Client().get(f"/api/public/invitations/{token}").json()
    assert "Meera" not in str(page) and "totals" not in page and "email" not in page
    assert Client().get(f"/api/invitations/{id}/guests").status_code == 401


def test_close_remove_and_export(tenant):
    id, token = create(tenant)
    answer(token, name="=HYPERLINK(1)")
    csv = tenant.http.get(f"/api/invitations/{id}/guests.csv").text
    assert "'=HYPERLINK(1)" in csv and "'+919876543210" in csv
    guest = tenant.http.get(f"/api/invitations/{id}/guests").json()["rows"][0]["id"]
    assert tenant.http.delete(f"/api/invitations/{id}/guests/{guest}").status_code == 200
    assert tenant.http.get(f"/api/invitations/{id}/guests").json()["rows"] == []
    tenant.http.post(f"/api/invitations/{id}/rsvp", json={"open": False})
    assert Client().get(f"/api/public/invitations/{token}").json()["open"] is False
    assert answer(token).status_code == 409
    tenant.http.post(f"/api/invitations/{id}/rsvp", json={"open": True})
    with system_session() as s:
        s.get_one(Invitation, id).starts_at = now() - timedelta(hours=1)
        s.commit()
    assert answer(token).status_code == 409


def test_bot_and_flood_protection(tenant):
    id, token = create(tenant)
    assert answer(token, company="x").status_code == 200  # a bot is not told that it failed
    assert tenant.http.get(f"/api/invitations/{id}/guests").json()["rows"] == []
    assert [answer(token).status_code for _ in range(21)][-1] == 429


def test_image_is_cleaned_and_shown(tenant):
    id, token = create(tenant)
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "secret location"
    Image.new("RGB", (2400, 1200), "red").save(out, "JPEG", exif=exif)
    assert tenant.http.post(f"/api/invitations/{id}/image", files={"file": ("a.jpg", out.getvalue())}).status_code == 200
    r = Client().get(f"/api/public/invitations/{token}/image")
    assert r.headers["content-type"] == "image/jpeg" and b"secret" not in r.content
    assert Image.open(io.BytesIO(r.content)).size == (1600, 800)
    assert tenant.http.post(f"/api/invitations/{id}/image", files={"file": ("a.jpg", b"<svg/>")}).status_code == 400


def test_emails_are_counted_and_never_sent_twice(tenant, smtp):
    id, token = create(tenant)
    assert mail(tenant, id, "a@example.org, B@example.org\nb@example.org; c@example.org").json() == {"queued": 3, "already": 0, "blocked": 0}
    run_account(tenant.account)
    assert mail(tenant, id, "a@example.org").status_code == 409
    key = uuid4().hex
    first = mail(tenant, id, "a@example.org d@example.org", key).json()
    assert first == {"queued": 1, "already": 1, "blocked": 0} == mail(tenant, id, "a@example.org d@example.org", key).json()
    run_account(tenant.account)
    assert sorted(x for x, _ in smtp.messages) == [f"{c}@example.org" for c in "abcd"] and tenant.usage()["used"] == 4
    assert token.encode() in smtp.messages[0][1]
    r = mail(tenant, id, "nope, e@example.org")
    assert r.status_code == 400 and "nope" in r.json()["message"]


def test_opted_out_guests_are_skipped(tenant, smtp):
    import re
    id, _ = create(tenant)
    mail(tenant, id, "a@example.org")
    run_account(tenant.account)
    token = re.search(rb"opt-out/([\w.=-]+)", smtp.messages[0][1].replace(b"=\r\n", b""))[1].decode()
    assert Client().post(f"/api/public/opt-out/{token}").status_code == 200
    second, _ = create(tenant, title="Another day")
    assert mail(tenant, second, "a@example.org b@example.org").json() == {"queued": 1, "already": 0, "blocked": 1}


def test_past_or_taken_down_invitations(tenant, admin):
    bad = tenant.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": {
        "title": "x", "starts_at": "2020-01-01T10:00", "place": "x"}})
    assert bad.status_code == 400
    id, token = create(tenant)
    mail(tenant, id, "a@example.org")
    Client().post("/api/public/abuse", json={"page_url": f"http://localhost:3000/v/{token}", "reason": "scam"})
    r = admin.get("/api/admin/abuse").json()["rows"][0]
    admin.post("/api" + r["take_down_url"], json={"down": True})
    assert Client().get(f"/api/public/invitations/{token}").status_code == 404 and answer(token).status_code == 404
    assert mail(tenant, id, "b@example.org").status_code == 409
    assert run_account(tenant.account) is None and tenant.usage()["held"] == 0


def test_email_has_a_calendar_file(tenant, smtp):
    id, _ = create(tenant, title="Opening; day,\nEND:VEVENT")
    mail(tenant, id, "a@example.org")
    run_account(tenant.account)
    m = message_from_bytes(smtp.messages[0][1], policy=policy.default)
    files = list(m.iter_attachments())
    assert [f.get_filename() for f in files] == ["invitation.ics"]
    ics = files[0].get_content().decode()
    assert "METHOD:PUBLISH" in ics and ics.count("\r\nEND:VEVENT") == 1 and "DTSTART:" in ics and "DTEND" not in ics
    assert "ATTENDEE" not in ics  # guests never see each other
    assert any(part.get_content_type() == "text/calendar" for part in m.walk())


def test_only_an_invitation_that_was_not_emailed_can_be_deleted(tenant, smtp):
    (draft, _), (sent, _) = create(tenant), create(tenant)
    assert Tenant(port=smtp.port).http.delete(f"/api/invitations/{draft}").status_code == 404
    assert tenant.http.delete(f"/api/invitations/{draft}").status_code == 200
    assert tenant.http.get(f"/api/invitations/{draft}").status_code == 404
    mail(tenant, sent, "a@example.org")
    assert tenant.http.delete(f"/api/invitations/{sent}").status_code == 409
