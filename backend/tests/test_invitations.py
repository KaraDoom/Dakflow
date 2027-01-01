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
    assert g["totals"] == {"yes": 1, "maybe": 1, "no": 1, "coming": 4, "waiting": 0} and len(g["rows"]) == 3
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


# --- Bigger events ------------------------------------------------------------------------

def news(t, id, path="news", **kw):
    return t.http.post(f"/api/invitations/{id}/{path}", json={"key": uuid4().hex, "smtp_account_id": str(t.account), **kw})


def change(t, id, **kw):
    d = t.http.get(f"/api/invitations/{id}").json()
    return t.http.put(f"/api/invitations/{id}", json={k: d[k] for k in ("title", "starts_at", "place", "message")} | kw)


def mails(smtp):
    out = []
    for to, raw in smtp.messages:
        m = message_from_bytes(raw, policy=policy.default)
        ics = next((p.get_content() for p in m.walk() if p.get_content_type() == "text/calendar"), "")
        out.append((to, m["Subject"], m.get_body(("plain",)).get_content(), ics.replace("\r\n ", "")))
    smtp.messages.clear()
    return out


def test_places_and_waiting_list(tenant, smtp):
    id, token = create(tenant, capacity=3, waiting_list=True)
    assert answer(token, "a@example.org", guests=2).json()["waiting"] is False
    assert answer(token, "b@example.org", guests=2).json()["waiting"] is True
    assert answer(token, "c@example.org", "maybe", 9).json()["waiting"] is False  # only a yes takes places
    assert answer(token, "a@example.org", guests=3).json()["waiting"] is False  # their own 2 count once
    r = answer(token, "a@example.org", guests=4)
    assert r.status_code == 409 and r.json()["field"] == "guests"  # and the place they have is not lost
    g = tenant.http.get(f"/api/invitations/{id}/guests?answer=waiting").json()
    assert g["totals"] == {"yes": 1, "maybe": 1, "no": 0, "coming": 3, "waiting": 2} and [x["name"] for x in g["rows"]] == ["Meera"]
    page = Client().get(f"/api/public/invitations/{token}").json()
    assert page["full"] and page["waiting_list"] and "capacity" not in page
    mail(tenant, id, "a@example.org")
    r = tenant.http.post(f"/api/invitations/{id}/guests/{g['rows'][0]['id']}/place")
    assert r.json() == {"emailed": True} and tenant.http.post(f"/api/invitations/{id}/guests/{g['rows'][0]['id']}/place").status_code == 409
    run_account(tenant.account)
    assert sorted((m[0], m[1]) for m in mails(smtp))[1][0] == "b@example.org"
    change(tenant, id, waiting_list=False)
    assert answer(token, "d@example.org").status_code == 409


def test_event_questions(tenant, smtp):
    id, token = create(tenant, questions=[{"id": "food", "label": "Food", "kind": "choice", "options": ["Veg", "Not veg"], "required": True}])
    assert answer(token).json()["field"] == "answers.food"
    assert answer(token, answer="no").status_code == 200  # nobody who stays away has to choose food
    assert answer(token, answers={"food": "Veg"}).status_code == 200
    change(tenant, id, questions=[])
    csv = tenant.http.get(f"/api/invitations/{id}/guests.csv").text
    assert "Food" in csv.splitlines()[0] and "Veg" in csv.splitlines()[1]


def test_online_event_shows_the_link_only_to_guests(tenant):
    id, token = create(tenant, mode="video", place="", link="https://meet.example.com/party")
    http = Client()
    assert "party" not in http.get(f"/api/public/invitations/{token}").text
    assert "party" not in http.get(f"/api/public/invitations/{token}/event.ics").text
    assert answer(token, answer="no").json()["join"] == []
    assert "https://meet.example.com/party" in str(answer(token).json()["join"])
    for bad in ({"mode": "in_person", "place": ""}, {"link": "http://a.example.com"}, {"color": "red"}, {"ends_at": now().isoformat()},
                {"reply_by": (now() + timedelta(days=40)).isoformat()}, {"capacity": 0}):
        assert tenant.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": {
            "title": "x", "starts_at": (now() + timedelta(days=20)).isoformat(), "place": "Pune", **bad}}).status_code in (400, 422), bad


def test_replies_close_on_the_last_day(tenant):
    id, token = create(tenant, reply_by=(now() + timedelta(days=5)).isoformat())
    assert answer(token).status_code == 200
    with system_session() as s:
        s.query(Invitation).update({"reply_by": now() - timedelta(minutes=1)})
        s.commit()
    assert answer(token).status_code == 409 and Client().get(f"/api/public/invitations/{token}").json()["open"] is False


def test_guests_hear_about_a_change_once_and_only_when_asked(tenant, smtp):
    id, token = create(tenant)
    change(tenant, id, place="Aundh")
    assert not tenant.http.get(f"/api/invitations/{id}").json()["changed"]  # nobody knows about it yet
    mail(tenant, id, "a@example.org, b@example.org")
    run_account(tenant.account)
    answer(token, "b@example.org", "no")
    answer(token, "c@example.org", "maybe")
    answer(token)  # a phone number
    mails(smtp)
    change(tenant, id, message="Only the text")
    assert not tenant.http.get(f"/api/invitations/{id}").json()["changed"]
    change(tenant, id, place="Kothrud; Pune")
    d = tenant.http.get(f"/api/invitations/{id}").json()
    assert d["changed"] and d["reach"] == 2
    key = uuid4().hex
    assert news(tenant, id, key=key, message="New hall").json() == news(tenant, id, key=key, message="New hall").json() == {"queued": 2}
    run_account(tenant.account)
    got = mails(smtp)
    assert sorted(m[0] for m in got) == ["a@example.org", "c@example.org"] and tenant.usage()["used"] == 4
    assert all("New hall" in m[2] and "Kothrud" in m[2] and "SEQUENCE:" in m[3] and "Meera" not in m[2] + m[3] for m in got)
    assert not tenant.http.get(f"/api/invitations/{id}").json()["changed"]
    change(tenant, id, place="Baner")
    assert news(tenant, id, smtp_account_id=None).json() == {"queued": 0} and not tenant.http.get(f"/api/invitations/{id}").json()["changed"]


def test_cancelled_event(tenant, smtp):
    id, token = create(tenant)
    mail(tenant, id, "a@example.org")
    run_account(tenant.account)
    mail(tenant, id, "late@example.org")
    mails(smtp)
    assert news(tenant, id, "cancel", message="It rains").json() == {"queued": 1}
    run_account(tenant.account)
    (to, subject, body, ics), = mails(smtp)  # the invitation that was still waiting is not sent
    assert to == "a@example.org" and "It rains" in body and "METHOD:CANCEL" in ics and tenant.usage()["held"] == 0
    page = Client().get(f"/api/public/invitations/{token}").json()
    assert page["cancelled"] and not page["open"] and answer(token).status_code == 409
    assert mail(tenant, id, "b@example.org").status_code == 409 and news(tenant, id, "cancel").status_code == 409
    assert change(tenant, id, place="x").status_code == 409


def test_event_reminders_go_out_once(tenant, smtp):
    from app.events import send_reminders
    id, token = create(tenant, starts_at=(now() + timedelta(hours=23)).isoformat(), reminders=[60, 1440], remind_from=str(tenant.account))
    mail(tenant, id, "a@example.org")
    run_account(tenant.account)
    mails(smtp)
    assert send_reminders() == []  # the day before had passed when this was written
    with system_session() as s:
        s.query(Invitation).update({"starts_at": now() + timedelta(minutes=50)})
        s.commit()
    assert send_reminders() == [tenant.account] and send_reminders() == []
    run_account(tenant.account)
    assert [m[0] for m in mails(smtp)] == ["a@example.org"] and tenant.usage()["used"] == 2
    # A later date brings the reminder back.
    change(tenant, id, starts_at=(now() + timedelta(days=3)).isoformat())
    with system_session() as s:
        s.query(Invitation).update({"starts_at": now() + timedelta(minutes=50)})
        s.commit()
    assert send_reminders() == [tenant.account]
    # It is not sent after the start.
    with system_session() as s:
        s.query(Invitation).update({"starts_at": now() - timedelta(minutes=1)})
        s.commit()
    run_account(tenant.account)
    assert mails(smtp) == [] and tenant.usage()["held"] == 0


def test_a_reminder_that_cannot_go_out_tells_the_host(tenant, smtp):
    from app.events import send_reminders
    id, _ = create(tenant, starts_at=(now() + timedelta(days=2)).isoformat(), reminders=[1440], remind_from=str(tenant.account))
    mail(tenant, id, "a@example.org")
    run_account(tenant.account)
    tenant.http.delete(f"/api/smtp/{tenant.account}")
    with system_session() as s:
        s.query(Invitation).update({"starts_at": now() + timedelta(hours=5)})
        s.commit()
    assert send_reminders() == [] and send_reminders() == []
    assert tenant.http.get(f"/api/invitations/{id}").json()["remind_problem"]


def test_reminders_need_an_email_account(tenant):
    r = tenant.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": {
        "title": "x", "starts_at": (now() + timedelta(days=9)).isoformat(), "place": "Pune", "reminders": [60]}})
    assert r.status_code in (400, 404, 409, 422)
