from datetime import datetime, timedelta
from email import message_from_bytes, policy
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import captcha, sender
from app.config import settings
from app.db import system_session, tenant_session
from app.models import Appointment, Business, Calendar, Send, SmtpAccount, Subscription
from app.sender import drop_late_reminders, due_accounts, run_account
from app.timeutil import now
from conftest import Client, Tenant

INDIA = ZoneInfo("Asia/Kolkata")
ALWAYS = [[["00:00", "23:30"]]] * 7


def day(n: int, clock="10:00") -> datetime:
    h, m = map(int, clock.split(":"))
    return (now().astimezone(INDIA) + timedelta(days=n)).replace(hour=h, minute=m, second=0, microsecond=0)


@pytest.fixture
def shop(smtp):
    return make_shop(smtp.port)


def make_shop(port, **kw):
    t = Tenant(port=port, **kw)
    t.service = t.http.post("/api/services", json={"name": "Haircut", "minutes": 60}).json()["id"]
    r = t.http.put("/api/calendar", json={"enabled": True, "timezone": "Asia/Kolkata", "smtp_account_id": str(t.account), "hours": ALWAYS})
    assert r.status_code == 200, r.text
    t.link = t.http.get("/api/calendar").json()["url"].split("/b/")[1]
    return t


def form(t, start, email="client@example.org", key=None, **kw):
    return t.http.post("/api/appointments", json={
        "key": key or uuid4().hex, "service_id": t.service, "start": start.isoformat(), "smtp_account_id": str(t.account),
        "client_name": "Ravi", "client_email": email, **kw})


def visit(t, start, email="visitor@example.org", http=None, **kw):
    return (http or Client()).post(f"/api/public/booking/{t.link}", json={
        "key": uuid4().hex, "service_id": t.service, "start": start.isoformat(), "client_name": "Visitor", "client_email": email, **kw})


def set_start(id, start):
    """Move an appointment in time without the app, as if days had passed."""
    with system_session() as s:
        a = s.get_one(Appointment, id)
        a.ends_at, a.starts_at = start + (a.ends_at - a.starts_at), start
        for x in s.scalars(select(Send).where(Send.appointment_id == a.id, Send.kind == "reminder")):
            x.not_before = start - timedelta(hours=24)
        s.commit()


def kinds(t, status="accepted"):
    return sorted(x.kind for x in t.sends() if x.status == status)


def test_form_booking_sends_invite_now_and_one_reminder_later(shop, smtp):
    r = form(shop, day(3))
    assert r.status_code == 200, r.text
    id = r.json()["id"]
    assert shop.usage()["held"] == 2  # the confirmation and the reserved reminder
    run_account(shop.account)
    assert kinds(shop) == ["booking"] and kinds(shop, "queued") == ["reminder"]
    m = message_from_bytes(smtp.messages[0][1], policy=policy.default)
    parts = {p.get_content_type(): p for p in m.walk()}
    assert parts["text/calendar"].get_param("method") == "REQUEST"
    ics = parts["text/calendar"].get_content()
    assert f"DTSTART:{day(3).astimezone(ZoneInfo('UTC')):%Y%m%dT%H%M%SZ}" in ics and all(len(x) <= 75 for x in ics.splitlines())
    assert "10:00 am (India time)" in parts["text/plain"].get_content()
    # Nothing more is due until 24 hours before.
    assert due_accounts() == [] and run_account(shop.account) is False
    set_start(id, now() + timedelta(hours=23))
    assert due_accounts() == [shop.account]
    run_account(shop.account)
    run_account(shop.account)
    assert kinds(shop) == ["booking", "reminder"] and len(smtp.messages) == 2
    assert shop.usage()["used"] == 2 and shop.usage()["held"] == 0


def test_no_reminder_when_booked_less_than_a_day_before(shop):
    form(shop, now() + timedelta(hours=5))
    assert [x.kind for x in shop.sends()] == ["booking"]


def test_reserved_reminder_goes_out_after_limit_and_after_plan_ends(smtp):
    shop = make_shop(smtp.port, emails=2)
    id = form(shop, day(5)).json()["id"]
    run_account(shop.account)
    assert form(shop, day(6)).status_code == 409  # nothing left for new emails
    with system_session() as s:
        s.scalars(select(Subscription).where(Subscription.business_id == shop.id)).one().ends_at = now()
        s.commit()
    set_start(id, now() + timedelta(hours=2))
    run_account(shop.account)
    assert kinds(shop) == ["booking", "reminder"]


def test_database_refuses_double_booking(shop):
    assert form(shop, day(3)).status_code == 200
    assert form(shop, day(3, "10:30")).status_code == 409
    assert form(shop, day(3, "09:30")).status_code == 409
    assert form(shop, day(3, "11:00")).status_code == 200  # back to back is fine
    assert visit(shop, day(3)).status_code == 409
    # Even code that skips every check is stopped by the database.
    with tenant_session(shop.id) as s, pytest.raises(IntegrityError, match="appointments_no_overlap"):
        s.add(Appointment(business_id=shop.id, service_id=shop.service, service_name="x", starts_at=day(3), ends_at=day(3, "10:15"),
                          client_name="x", client_email="x@example.org", source="form", public_token="x"))
        s.flush()


def test_two_visitors_at_the_same_moment_get_one_booking(shop):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(pool.map(lambda n: visit(shop, day(4), f"v{n}@example.org").status_code, range(6)))
    assert codes == [200] + [409] * 5


def test_double_click_books_once(shop):
    key = uuid4().hex
    a, b = form(shop, day(3), key=key), form(shop, day(3), key=key)
    assert a.json() == b.json() and len(shop.sends()) == 2


def test_cancel_and_other_businesses_free_the_time(shop, smtp):
    other = make_shop(smtp.port)
    id = form(shop, day(3)).json()["id"]
    assert form(other, day(3)).status_code == 200
    run_account(shop.account)
    assert shop.http.post(f"/api/appointments/{id}/cancel").status_code == 200
    assert shop.http.post(f"/api/appointments/{id}/cancel").status_code == 200  # twice changes nothing
    run_account(shop.account)
    assert kinds(shop) == ["booking", "cancel"] and kinds(shop, "cancelled") == ["reminder"]
    assert shop.usage()["used"] == 2 and shop.usage()["held"] == 0 and shop.usage()["left"] == 998
    assert b"METHOD:CANCEL" in smtp.messages[-1][1] or b"CANCEL" in smtp.messages[-1][1]
    assert form(shop, day(3)).status_code == 200


def test_moving_moves_the_reminder(shop):
    id = form(shop, day(3)).json()["id"]
    run_account(shop.account)
    assert shop.http.post(f"/api/appointments/{id}/move", json={"start": day(6).strftime("%Y-%m-%dT%H:%M")}).status_code == 200
    reminder = next(x for x in shop.sends() if x.kind == "reminder")
    assert reminder.status == "queued" and reminder.not_before == day(5)
    assert shop.http.post(f"/api/appointments/{id}/move", json={"start": (now() + timedelta(hours=3)).isoformat()}).status_code == 200
    assert kinds(shop, "cancelled") == ["reminder"]
    # Moving it far away again books a new reminder.
    assert shop.http.post(f"/api/appointments/{id}/move", json={"start": day(8).isoformat()}).status_code == 200
    assert kinds(shop, "queued").count("reminder") == 1


def test_visitor_text_never_reaches_an_email(shop, smtp):
    r = visit(shop, day(3), client_name="CLICK evil.example NOW", client_phone="+91 555 FREE")
    assert r.status_code == 200, r.text
    id = shop.http.get("/api/appointments").json()["rows"][0]["id"]
    set_start(id, now() + timedelta(hours=20))
    run_account(shop.account)
    shop.http.post(f"/api/appointments/{id}/move", json={"start": day(7).isoformat()})
    run_account(shop.account)
    shop.http.post(f"/api/appointments/{id}/cancel")
    run_account(shop.account)
    assert len(smtp.messages) == 4
    for _, raw in smtp.messages:
        for part in message_from_bytes(raw, policy=policy.default).walk():
            if not part.is_multipart():
                body = part.get_payload(decode=True).decode()
                assert "evil" not in body and "FREE" not in body


def test_client_page_confirm_new_time_and_cancel(shop):
    token = visit(shop, day(3)).json()["token"]
    url, http = f"/api/public/appointments/{token}", Client()
    assert http.get(url).json()["status"] == "booked"  # opening it does not confirm
    assert "client_name" not in http.get(url).json()
    assert http.post(url, json={"action": "confirm"}).status_code == 200
    assert http.get(url).json()["status"] == "confirmed"
    days = http.get(f"{url}/times").json()["days"]
    new = days[sorted(days)[-1]][0]
    assert http.post(url, json={"action": "new_time", "start": new}).status_code == 200
    a = shop.http.get("/api/appointments?view=requests").json()["rows"][0]
    assert shop.http.get("/api/dashboard").json()["time_requests"] == 1
    assert datetime.fromisoformat(a["starts_at"]) == day(3)  # nothing moves until the business agrees
    assert shop.http.post(f"/api/appointments/{a['id']}/request", json={"accept": False}).status_code == 200
    assert http.get(url).json()["requested_start"] is None and "kept" in kinds(shop, "queued")
    http.post(url, json={"action": "new_time", "start": new})
    assert shop.http.post(f"/api/appointments/{a['id']}/request", json={"accept": True}).status_code == 200
    assert datetime.fromisoformat(http.get(url).json()["starts_at"]) == datetime.fromisoformat(new)
    assert http.post(url, json={"action": "cancel"}).status_code == 200
    assert http.post(url, json={"action": "confirm"}).status_code == 409


def test_public_booking_only_offers_real_free_times(shop):
    http, url = Client(), f"/api/public/booking/{shop.link}"
    shop.http.post("/api/blocked-dates", json={"first": day(2).date().isoformat()})
    form(shop, day(3))
    days = http.get(f"{url}/times?service_id={shop.service}").json()["days"]
    assert day(2).date().isoformat() not in days
    assert not {day(3), day(3, "09:30"), day(3, "10:30")} & {datetime.fromisoformat(x) for x in days[day(3).date().isoformat()]}
    assert visit(shop, day(2)).status_code == 409  # blocked
    assert visit(shop, day(4, "10:07")).status_code == 409  # not an offered time
    assert visit(shop, day(200)).status_code == 409
    assert visit(shop, now() - timedelta(days=1)).status_code == 409
    shop.http.put("/api/calendar", json={"enabled": False, "timezone": "Asia/Kolkata", "smtp_account_id": None, "hours": ALWAYS})
    assert http.get(url).json()["open"] is False and visit(shop, day(4)).status_code == 409


def test_public_booking_limits(shop):
    for n in range(3):
        assert visit(shop, day(3 + n)).status_code == 200
    assert visit(shop, day(9)).status_code == 409  # three open bookings for one address
    assert visit(shop, day(9), "bot@example.org", company="x").status_code == 400
    codes = [visit(shop, day(10 + n), f"n{n}@example.org").status_code for n in range(8)]
    assert codes[-1] == 429  # too many from one internet address


def test_captcha_is_checked_and_required_in_production(shop, monkeypatch):
    monkeypatch.setattr(settings(), "turnstile_site_key", "site")
    monkeypatch.setattr(settings(), "turnstile_secret_key", "secret")
    monkeypatch.setattr(captcha, "_ask", lambda token, ip: {"success": token == "good"})
    assert visit(shop, day(3)).status_code == 400
    assert visit(shop, day(3), captcha="bad").status_code == 400
    assert visit(shop, day(3), captcha="good").status_code == 200
    monkeypatch.setattr(settings(), "turnstile_secret_key", "")
    monkeypatch.setattr(settings(), "environment", "production")
    assert Client().get(f"/api/public/booking/{shop.link}").json()["open"] is False
    assert visit(shop, day(4), captcha="good").status_code == 503


def test_link_booking_stands_when_no_email_can_be_sent(smtp):
    shop = make_shop(smtp.port, emails=0)
    r = visit(shop, day(3))
    assert r.status_code == 200 and r.json()["emailed"] is False
    d = shop.http.get("/api/dashboard").json()
    assert "emails left" in d["missed_reminders"][0]["why"]


def test_failed_reminder_shows_on_the_dashboard(shop, smtp):
    id = form(shop, day(3)).json()["id"]
    run_account(shop.account)
    smtp.rcpt_reply["client@example.org"] = b"550 5.1.1 No such user"
    set_start(id, now() + timedelta(hours=10))
    run_account(shop.account)
    missed = shop.http.get("/api/dashboard").json()["missed_reminders"]
    assert missed[0]["id"] == id and "No such user" in missed[0]["why"]


def test_reminder_is_never_sent_after_the_appointment_started(shop, smtp):
    id = form(shop, day(3)).json()["id"]
    run_account(shop.account)
    set_start(id, now() - timedelta(minutes=5))
    run_account(shop.account)
    assert len(smtp.messages) == 1 and kinds(shop, "failed") == ["reminder"]
    id = form(shop, day(4)).json()["id"]
    set_start(id, now() - timedelta(minutes=70) - timedelta(hours=2))
    assert drop_late_reminders() == 1 and shop.usage()["held"] == 1  # only the new confirmation is held


def upload(t, *rows):
    content = "Name,Email,Service,Date,Time\n" + "\n".join(rows)
    r = t.http.post("/api/appointments/csv/read", files={"file": ("a.csv", content.encode())}).json()
    return {"content": r["content"], "mapping": r["mapping"]}


def test_csv_checks_clashes_and_books(shop):
    form(shop, day(3))
    d, e = day(3).strftime("%d/%m/%Y"), day(4).strftime("%d/%m/%Y")
    shop.http.post("/api/blocked-dates", json={"first": day(4).date().isoformat()})
    data = upload(shop, f"A,a@example.org,haircut,{d},10:30", f"B,b@example.org,Haircut,{d},2:30 PM", f"C,c@example.org,Haircut,{d},15:00",
                  f"D,bad,Massage,{d},99", f"E,e@example.org,Haircut,{e},12:00", "F,f@example.org,Haircut,01/01/2020,12:00")
    rows = shop.http.post("/api/appointments/csv/preview", json=data).json()["rows"]
    assert "Clashes with an appointment" in rows[0]["errors"][0] and "Clashes with row 3" in rows[2]["errors"][0]
    assert len(rows[3]["errors"]) == 3 and rows[4]["warnings"] == ["You blocked this date."] and "past" in rows[5]["errors"][0]
    body = {**data, "key": uuid4().hex, "smtp_account_id": str(shop.account)}
    assert shop.http.post("/api/appointments/csv/create", json=body).json() == {"booked": 2}
    assert shop.http.post("/api/appointments/csv/create", json=body).json() == {"booked": 2}  # pressed twice
    assert len(shop.http.get("/api/appointments").json()["rows"]) == 3
    assert shop.usage()["held"] == 6


def test_csv_books_nothing_when_emails_run_out(smtp):
    shop = make_shop(smtp.port, emails=3)
    d = day(3).strftime("%d/%m/%Y")
    data = upload(shop, f"A,a@example.org,Haircut,{d},10:00", f"B,b@example.org,Haircut,{d},12:00")
    r = shop.http.post("/api/appointments/csv/create", json={**data, "key": uuid4().hex, "smtp_account_id": str(shop.account)})
    assert r.status_code == 409 and shop.http.get("/api/appointments").json()["rows"] == [] and shop.usage()["held"] == 0


def test_suspended_business_takes_no_bookings_or_replies(shop):
    token = visit(shop, day(3)).json()["token"]
    with system_session() as s:
        s.get_one(Business, shop.id).status = "suspended"
        s.commit()
    assert visit(shop, day(4)).status_code == 409
    assert Client().post(f"/api/public/appointments/{token}", json={"action": "confirm"}).status_code == 403


def test_take_down_booking_and_appointment(shop, admin):
    token = visit(shop, day(3)).json()["token"]
    http = Client()
    for path in (f"/a/{token}", f"/b/{shop.link}", "/nothing/here"):
        assert http.post("/api/public/abuse", json={"page_url": "http://localhost:3000" + path, "reason": "spam"}).status_code == 200
    rows = admin.get("/api/admin/abuse").json()["rows"]
    assert {r["page_kind"] for r in rows} == {"appointment", "booking", ""}
    for r in rows:
        if r["take_down_url"]:
            assert admin.post("/api" + r["take_down_url"], json={"down": True}).status_code == 200
    assert http.get(f"/api/public/appointments/{token}").status_code == 404
    assert http.get(f"/api/public/booking/{shop.link}").status_code == 404
    assert shop.usage()["held"] == 0  # waiting emails about the page are stopped


def test_reminder_can_be_cancelled_so_the_account_can_be_removed(shop):
    form(shop, day(3))
    run_account(shop.account)
    assert shop.http.delete(f"/api/smtp/{shop.account}").status_code == 409
    x = next(x for x in shop.sends() if x.kind == "reminder")
    assert shop.http.post(f"/api/emails/{x.id}/cancel").status_code == 200
    assert shop.http.post(f"/api/emails/{x.id}/cancel").status_code == 409
    assert shop.http.delete(f"/api/smtp/{shop.account}").status_code == 200
