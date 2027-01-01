"""Meeting types, the booking page, questions, reminders, guests, and what clients can change themselves."""
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from uuid import uuid4

from app.db import system_session
from app.models import Appointment
from app.sender import run_account
from app.timeutil import now
from conftest import Client, Tenant
from test_appointments import ALWAYS, INDIA, day, form, kinds, make_shop, set_start, shop, visit  # noqa: F401


def typed(t, **kw):
    """A meeting type, which the helpers then book."""
    r = t.http.post("/api/services", json={"name": f"Call {uuid4().hex[:5]}", "minutes": 60, **kw})
    assert r.status_code == 200, r.text
    t.service = r.json()["id"]
    return next(x for x in t.http.get("/api/calendar").json()["services"] if x["id"] == t.service)


def texts(smtp, to=None):
    out = []
    for rcpt, raw in smtp.messages:
        if to in (None, rcpt):
            m = message_from_bytes(raw, policy=policy.default)
            ics = next((p.get_content() for p in m.walk() if p.get_content_type() == "text/calendar"), "")
            out.append((m["Subject"], m.get_body(("plain",)).get_content(), ics.replace("\r\n ", "")))
    return out


def times(t, **params):
    r = Client().get(f"/api/public/booking/{t.link}/times", params={"service_id": t.service, **params})
    assert r.status_code == 200, r.text
    return {datetime.fromisoformat(x) for v in r.json()["days"].values() for x in v}


def page(token):
    return Client().get(f"/api/public/appointments/{token}").json()


# --- How to meet --------------------------------------------------------------------------

def test_each_way_to_meet_reaches_the_email_and_the_calendar(shop, smtp):
    typed(shop, ways=[{"kind": "phone", "caller": "client", "phone": "+91 20 5550 1234"}, {"kind": "video", "link": "https://meet.example.com/abc"},
                      {"kind": "in_person", "address": "12 MG Road; Pune"}, {"kind": "client_place"}])
    assert visit(shop, day(3)).json()["field"] == "way"  # there is a choice, so it must be made
    say = {"phone": "Call us at +91 20 5550 1234", "video": "https://meet.example.com/abc", "in_person": "12 MG Road; Pune", "client_place": "At your address"}
    for n, (way, text) in enumerate(say.items()):
        r = visit(shop, day(3 + n), f"{way}@example.org", way=way, address="EVIL VISITOR ADDRESS")
        assert r.status_code == 200, r.text
        assert page(r.json()["token"])["way"]["kind"] == way
        run_account(shop.account)
        subject, body, ics = texts(smtp, f"{way}@example.org")[0]
        assert text in body and text.replace(";", "\\;") in ics and "EVIL" not in body + ics, way
        assert "LOCATION:" in ics
    row = shop.http.get("/api/appointments").json()["rows"][-1]
    assert row["way"] == {"kind": "client_place", "address": "EVIL VISITOR ADDRESS"}  # the business needs it


def test_what_each_way_needs(shop):
    typed(shop, ways=[{"kind": "phone"}])
    assert visit(shop, day(3)).json()["field"] == "client_phone"
    assert visit(shop, day(3), client_phone="98765 43210").status_code == 200
    typed(shop, ways=[{"kind": "client_place"}])
    assert visit(shop, day(4)).json()["field"] == "address"
    assert visit(shop, day(4), way="video").json()["field"] == "way"
    for bad in ([], [{"kind": "fax"}], [{"kind": "video", "link": "http://x.example.com"}], [{"kind": "video", "link": "javascript:alert(1)"}],
                [{"kind": "video"}, {"kind": "video"}]):
        assert shop.http.post("/api/services", json={"name": "x", "minutes": 30, "ways": bad}).status_code == 422, bad


def test_the_video_link_is_not_public_and_can_follow_later(shop, smtp):
    typed(shop, ways=[{"kind": "video", "link": "https://meet.example.com/secret"}])
    assert "secret" not in Client().get(f"/api/public/booking/{shop.link}").text
    typed(shop, ways=[{"kind": "video"}])
    token = visit(shop, day(3)).json()["token"]
    run_account(shop.account)
    assert "We will send you the link" in texts(smtp)[0][1]
    id = shop.http.get("/api/appointments").json()["rows"][0]["id"]
    assert shop.http.post(f"/api/appointments/{id}/way", json={"kind": "video", "link": "https://meet.example.com/new", "message": "Here it is"}).status_code == 200
    run_account(shop.account)
    subject, body, ics = texts(smtp)[1]
    assert "https://meet.example.com/new" in body and "Here it is" in body and "SEQUENCE:1" in ics
    assert page(token)["way"]["link"] == "https://meet.example.com/new"


def test_a_call_shows_the_clock_of_the_client_too(shop, smtp):
    typed(shop, ways=[{"kind": "phone", "caller": "client", "phone": "123456"}])
    visit(shop, day(3), zone="America/New_York")
    run_account(shop.account)
    assert "New York time" in texts(smtp)[0][1] and "10:00 am (India time)" in texts(smtp)[0][1]
    assert visit(shop, day(4), "b@example.org", zone="<b>Mars</b>").status_code == 200
    typed(shop)
    visit(shop, day(5), "c@example.org", zone="America/New_York")  # a visit happens in one place
    run_account(shop.account)
    assert all("Mars" not in b for _, b, _ in texts(smtp)) and "New York" not in texts(smtp, "c@example.org")[0][1]


# --- When ---------------------------------------------------------------------------------

def test_breaks_steps_notice_and_limits(shop):
    base = typed(shop)["id"]
    form(shop, day(3))
    typed(shop, minutes=30, gap_minutes=30, step_minutes=15, notice_minutes=2 * 1440, days_ahead=5, per_day=1)
    free = times(shop, days=10)
    on3 = sorted(t for t in free if t.astimezone(INDIA).date() == day(3).date())
    assert day(3, "09:00") in on3 and day(3, "09:15") not in on3 and day(3, "11:15") not in on3 and day(3, "11:30") in on3
    assert min(free) >= now() + timedelta(days=2) and max(free).astimezone(INDIA).date() == day(5).date()
    assert visit(shop, day(3, "11:15")).status_code == 409 and visit(shop, day(4, "12:15")).status_code == 200
    assert day(4).date() not in {t.astimezone(INDIA).date() for t in times(shop, days=10)}  # one a day
    shop.service = base  # the break also counts for the other meeting types
    assert day(4, "13:00") not in times(shop, days=10) and day(4, "13:30") in times(shop, days=10)


def test_own_hours_and_special_days(shop):
    week = [[["14:00", "16:00"]]] * 7
    typed(shop, hours=week)
    clock = lambda n: sorted(f"{t.astimezone(INDIA):%H:%M}" for t in times(shop, days=10) if t.astimezone(INDIA).date() == day(n).date())
    assert clock(3) == ["14:00", "14:30", "15:00"]
    d = day(3).date().isoformat()
    assert shop.http.post("/api/blocked-dates", json={"first": d, "hours": [["18:00", "19:30"]]}).status_code == 200
    assert clock(3) == ["18:00", "18:30"] and clock(4) == ["14:00", "14:30", "15:00"]
    assert shop.http.post("/api/blocked-dates", json={"first": d}).status_code == 200
    assert clock(3) == []
    shop.http.delete(f"/api/blocked-dates/{d}")
    assert len(clock(3)) == 3
    for bad in ([["18:00", "17:00"]], [["10:00", "12:00"], ["11:00", "13:00"]], [["x", "y"]]):
        assert shop.http.post("/api/blocked-dates", json={"first": d, "hours": bad}).status_code == 422
    assert shop.http.post("/api/services", json={"name": "x", "minutes": 30, "hours": [[]] * 7}).status_code == 422


# --- The page -----------------------------------------------------------------------------

def test_page_name_look_and_types(shop, smtp):
    x = typed(shop, name="First call", price="499.5", description="Hello")
    assert x["url"].endswith(f"/book/{shop.link}/first-call")
    hidden = typed(shop, name="VIP", listed=False)
    http = Client()
    d = http.get(f"/api/public/booking/{shop.link}").json()
    assert [s["name"] for s in d["services"]] == ["Haircut", "First call"] and d["services"][1]["price"] == "499.50" and d["services"][1]["currency"] == "INR"
    assert [s["name"] for s in http.get(f"/api/public/booking/{shop.link}?type=vip").json()["services"]] == ["VIP"]
    assert http.get(f"/api/public/booking/{shop.link}?type=nothing").status_code == 404
    look = {"title": "Meet Asha", "intro": "Choose a time", "color": "#1a7f5a", "slug": "asha", "notify": True}
    assert shop.http.put("/api/calendar/page", json=look).json()["url"].endswith("/book/asha")
    assert http.get("/api/public/booking/ASHA").json()["title"] == "Meet Asha" and http.get(f"/api/public/booking/{shop.link}").status_code == 404
    other = make_shop(smtp.port)
    assert other.http.put("/api/calendar/page", json=look).json()["field"] == "slug"
    for bad in ({"slug": "No Spaces"}, {"slug": "-x-"}, {"slug": ""}, {"color": "red"}, {"color": "#12345g"}):
        assert shop.http.put("/api/calendar/page", json=look | bad).status_code == 422, bad
    # A removed type is gone from the page, and its name can be used again.
    assert shop.http.put(f"/api/services/{hidden['id']}", json={"name": "VIP", "minutes": 60, "active": False}).status_code == 200
    assert http.get("/api/public/booking/asha?type=vip").status_code == 404
    again = typed(shop, name="VIP")
    assert again["slug"].startswith("vip-")


def test_old_links_keep_working(shop):
    with system_session() as s:
        from app.models import Calendar
        token = s.get_one(Calendar, shop.id).public_token
    assert Client().get(f"/api/public/booking/{token}").json()["slug"] == shop.link
    visitor = Client()
    visitor.post("/api/public/abuse", json={"page_url": f"http://localhost:3000/book/{shop.link}/haircut", "reason": "spam"})
    with system_session() as s:
        from sqlalchemy import select
        from app.models import AbuseReport
        assert s.scalar(select(AbuseReport.business_id)) == shop.id


def test_change_keeps_what_is_left_out(shop):
    x = typed(shop, name="Call", description="Long text", questions=[{"id": "a", "label": "Why?"}])
    shop.http.put(f"/api/services/{x['id']}", json={"name": "Call 2", "minutes": 45})
    y = next(s for s in shop.http.get("/api/calendar").json()["services"] if s["id"] == x["id"])
    assert (y["name"], y["minutes"], y["description"], y["slug"], len(y["questions"])) == ("Call 2", 45, "Long text", "call", 1)


# --- Questions ----------------------------------------------------------------------------

ASK = [{"id": "a", "label": "What is it about?", "kind": "text", "required": True}, {"id": "b", "label": "Size", "kind": "choice", "options": ["S", "L"]},
       {"id": "c", "label": "Days", "kind": "many", "options": ["Mon", "Tue", "Wed"]}]


def test_questions_and_answers(shop, smtp):
    typed(shop, questions=ASK)
    assert visit(shop, day(3)).json()["field"] == "answers.a"
    assert visit(shop, day(3), answers={"a": "x", "b": "XXL"}).json()["field"] == "answers.b"
    assert visit(shop, day(3), answers={"a": "x" * 301}).json()["field"] == "answers.a"
    assert visit(shop, day(3), answers={"a": "buy at evil.example", "b": "L", "c": ["Wed", "Mon"], "zz": "ignored"}).status_code == 200
    id = shop.http.get("/api/appointments").json()["rows"][0]["id"]
    assert [x["answer"] for x in shop.http.get(f"/api/appointments/{id}").json()["answers"]] == ["buy at evil.example", "L", "Mon, Wed"]
    run_account(shop.account)
    assert "evil" not in str(texts(smtp))
    for bad in ([{"id": "a", "label": "x", "kind": "choice", "options": ["one"]}], [{"id": "a", "label": "x"}] * 2, [{"id": f"q{n}", "label": "x"} for n in range(16)]):
        assert shop.http.post("/api/services", json={"name": "x", "minutes": 30, "questions": bad}).status_code == 422


# --- Reminders and more people ------------------------------------------------------------

def test_several_reminders_for_everyone(shop, smtp):
    typed(shop, reminders=[60, 1440, 1440, 2880])
    id = form(shop, day(3), guests=[{"name": "Bina", "email": "bina@example.org"}]).json()["id"]
    waiting = [(x.to_email, x.remind_minutes, x.not_before) for x in shop.sends() if x.kind == "reminder"]
    assert sorted({m for _, m, _ in waiting}) == [60, 1440, 2880] and len(waiting) == 6 and shop.usage()["held"] == 8
    assert all(at == day(3) - timedelta(minutes=m) for _, m, at in waiting)
    run_account(shop.account)
    guest = texts(smtp, "bina@example.org")[0]
    assert "/a/" not in guest[1] + guest[2] and "client@example.org" not in guest[2]  # the guest cannot cancel it, and sees nobody else
    assert "/a/" in texts(smtp, "client@example.org")[0][1]
    # A time in 26 hours leaves two reminders, and a later one brings the third back.
    shop.http.post(f"/api/appointments/{id}/move", json={"start": (now() + timedelta(hours=26)).isoformat()})
    assert sorted(x.remind_minutes for x in shop.sends() if x.kind == "reminder" and x.status == "queued") == [60, 60, 1440, 1440]
    shop.http.post(f"/api/appointments/{id}/move", json={"start": day(9).isoformat()})
    assert len([x for x in shop.sends() if x.kind == "reminder" and x.status == "queued"]) == 6
    # Nobody gets the same reminder twice, whatever the code does.
    shop.http.post(f"/api/appointments/{id}/cancel", json={"message": "Sorry, I am ill."})
    run_account(shop.account)
    assert shop.usage()["held"] == 0 and "Sorry, I am ill." in texts(smtp, "bina@example.org")[-1][1]


def test_people_added_and_taken_off(shop, smtp):
    id = form(shop, day(3)).json()["id"]
    run_account(shop.account)
    put = lambda *emails: shop.http.post(f"/api/appointments/{id}/guests", json={"guests": [{"email": e} for e in emails]})
    assert put("a@example.org", "b@example.org", "client@example.org").status_code == 200
    assert put("b@example.org").status_code == 200
    run_account(shop.account)
    assert [m[0].split(":")[0] for m in texts(smtp, "a@example.org")] == ["Your appointment is cancelled"]  # the first one had not left yet
    assert len(texts(smtp, "b@example.org")) == 1 and len(texts(smtp, "client@example.org")) == 1
    assert put(*[f"g{n}@example.org" for n in range(16)]).status_code == 422
    assert shop.http.get(f"/api/appointments/{id}").json()["guests"] == [{"name": "", "email": "b@example.org"}]


# --- Yes or no, and changes by the client ---------------------------------------------------

def test_a_booking_that_needs_a_yes(shop, smtp, outbox):
    typed(shop, needs_approval=True)
    r = visit(shop, day(3)).json()
    assert r["pending"] and page(r["token"])["status"] == "pending"
    assert [x.kind for x in shop.sends()] == ["asked"] and outbox[-1][1].startswith("A client asks for a booking")
    assert form(shop, day(3)).status_code == 409  # the time is kept
    assert shop.http.get("/api/dashboard").json()["time_requests"] == 1
    id = shop.http.get("/api/appointments?view=requests").json()["rows"][0]["id"]
    assert Client().post(f"/api/public/appointments/{r['token']}", json={"action": "confirm"}).status_code == 409
    assert Client().get(f"/api/public/appointments/{r['token']}/event.ics").status_code == 409
    assert shop.http.post(f"/api/appointments/{id}/accept").status_code == 200
    assert shop.http.post(f"/api/appointments/{id}/accept").status_code == 409
    run_account(shop.account)
    assert sorted(x.kind for x in shop.sends()) == ["asked", "booking", "reminder"]
    asked, booked = texts(smtp)
    assert not asked[2] and "not booked yet" in asked[1] and "METHOD:REQUEST" in booked[2]
    # No.
    token = visit(shop, day(4)).json()["token"]
    id = shop.http.get("/api/appointments?view=requests").json()["rows"][0]["id"]
    shop.http.post(f"/api/appointments/{id}/cancel", json={"message": "We are full."})
    run_account(shop.account)
    assert texts(smtp)[-1][0].startswith("Your booking was not accepted") and "We are full." in texts(smtp)[-1][1]
    assert page(token)["message"] == "We are full." and visit(shop, day(4), "x@example.org").status_code == 200


def test_client_moves_alone_until_the_limit(shop, smtp, outbox):
    typed(shop, client_moves=True, change_minutes=1440)
    token = visit(shop, day(3)).json()["token"]
    act = lambda **kw: Client().post(f"/api/public/appointments/{token}", json=kw)
    assert act(action="new_time", start=day(5, "15:00").isoformat()).status_code == 200
    d = page(token)
    assert datetime.fromisoformat(d["starts_at"]) == day(5, "15:00") and d["requested_start"] is None and d["can_change"]
    assert outbox[-1][1].startswith("A client moved")
    assert act(action="new_time", start=day(5, "15:10").isoformat()).status_code == 409
    id = shop.http.get("/api/appointments").json()["rows"][0]["id"]
    set_start(id, now() + timedelta(hours=20))
    assert not page(token)["can_change"]
    assert act(action="cancel").status_code == 409 and act(action="confirm").status_code == 200


def test_the_business_hears_about_clients_but_never_their_words(shop, outbox):
    outbox.clear()
    r = visit(shop, day(3), client_name="EVIL").json()
    Client().post(f"/api/public/appointments/{r['token']}", json={"action": "cancel"})
    assert [x[1] for x in outbox] == ["New booking: Haircut", "A client cancelled: Haircut"] and "EVIL" not in str(outbox)
    assert outbox[0][0] == shop.email and shop.usage()["used"] == 0
    shop.http.put("/api/calendar/page", json={"slug": shop.link, "notify": False})
    visit(shop, day(4))
    assert len(outbox) == 2


def test_double_click_tells_the_business_once(shop, outbox):
    outbox.clear()
    key = uuid4().hex
    assert visit(shop, day(3), key=key).json() == visit(shop, day(3), key=key).json() and len(outbox) == 1


# --- Price, calendar view, invitations to book ----------------------------------------------

def test_price_is_kept_and_can_be_paid(shop, smtp):
    x = typed(shop, price="1500", show_payment=True)
    token = visit(shop, day(3)).json()["token"]
    shop.http.put(f"/api/services/{x['id']}", json={"name": x["name"], "minutes": 60, "price": "2000"})
    d = page(token)
    assert d["price"] == "1500.00" and "am=1500.00" in d["pay"]["upi"]
    run_account(shop.account)
    assert "Price: ₹1,500.00" in texts(smtp)[0][1]
    for bad in ("0", "-5", "1.234"):
        assert shop.http.post("/api/services", json={"name": "x", "minutes": 30, "price": bad}).status_code == 422


def test_calendar_view(shop):
    form(shop, day(3))
    gone = form(shop, day(4)).json()["id"]
    shop.http.post(f"/api/appointments/{gone}/cancel")
    shop.http.post("/api/blocked-dates", json={"first": day(5).date().isoformat(), "note": "Holiday"})
    d = shop.http.get("/api/appointments/between", params={"first": day(0).date(), "last": day(6).date()}).json()
    assert len(d["rows"]) == 1 and d["days"] == [{"day": day(5).date().isoformat(), "note": "Holiday", "hours": []}]
    assert shop.http.get("/api/appointments/between", params={"first": day(0).date(), "last": day(90).date()}).status_code == 400


def test_invite_people_to_choose_a_time(shop, smtp):
    x = typed(shop, name="Demo")
    send = lambda **kw: shop.http.post(f"/api/services/{x['id']}/invite", json={"key": uuid4().hex, "smtp_account_id": str(shop.account), "emails": "a@example.org, b@example.org", "message": "Let us talk.", **kw})
    assert send().json() == {"queued": 2, "already": 0, "blocked": 0}
    run_account(shop.account)
    subject, body, _ = texts(smtp)[0]
    assert subject == "Choose a time: Demo with Asha Studio" and x["url"] in body and "Let us talk." in body and "opt-out" in body
    assert shop.http.get("/api/mailings").json()["rows"] == [] and shop.usage()["used"] == 2
    other = make_shop(smtp.port)
    assert other.http.post(f"/api/services/{x['id']}/invite", json={"key": uuid4().hex, "smtp_account_id": str(other.account), "emails": "a@example.org"}).status_code == 404
    shop.http.put("/api/calendar", json={"enabled": False})
    assert send().status_code == 409


def test_event_file_download(shop):
    token = visit(shop, day(3)).json()["token"]
    r = Client().get(f"/api/public/appointments/{token}/event.ics")
    assert r.status_code == 200 and "text/calendar" in r.headers["content-type"] and "BEGIN:VEVENT" in r.text


def test_photo_is_cleaned_and_private_until_shown(shop):
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (900, 900), "blue").save(out, "PNG")
    url = f"/api/public/booking/{shop.link}/photo"
    assert Client().get(url).status_code == 404
    assert shop.http.post("/api/calendar/photo", files={"file": ("a.png", out.getvalue())}).status_code == 200
    assert Image.open(io.BytesIO(Client().get(url).content)).size == (400, 400)
    assert shop.http.delete("/api/calendar/photo").status_code == 200 and Client().get(url).status_code == 404


def test_another_business_cannot_touch_any_of_it(shop, smtp):
    x, id = typed(shop), form(shop, day(3)).json()["id"]
    other = Tenant("Bilal Traders", port=smtp.port)
    for method, url, body in (
            ("PUT", f"/api/services/{x['id']}", {"name": "x", "minutes": 30}), ("POST", f"/api/appointments/{id}/accept", None),
            ("POST", f"/api/appointments/{id}/way", {"kind": "in_person"}), ("POST", f"/api/appointments/{id}/guests", {"guests": []})):
        other.http.get("/api/calendar")
        assert other.http.request(method, url, json=body).status_code == 404, url
    assert other.http.get("/api/appointments/between", params={"first": day(0).date(), "last": day(6).date()}).json()["rows"] == []
