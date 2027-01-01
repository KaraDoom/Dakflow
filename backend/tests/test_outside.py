"""Google, Microsoft and Zoom, played by a small stand-in. Nothing here goes to the real companies."""
import base64
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app import outside, tasks
from app.api import appointments as api
from app.db import system_session, tenant_session
from app.models import Appointment, Connection, Send
from app.security import decrypt
from app.sender import run_account
from app.timeutil import now

from conftest import Client, Tenant

KEYS = {p: {f"{p}_client_id": f"{p}-client", f"{p}_client_secret": "a-secret"} for p in outside.PROVIDERS}
ALL = {"google": " ".join(outside.PROVIDERS["google"].scopes), "microsoft": "openid Calendars.ReadWrite",
       "zoom": "meeting:write:meeting meeting:update:meeting meeting:delete:meeting user:read:user"}


class World:
    """What the other companies know."""

    def __init__(self):
        self.calls, self.events, self.meetings, self.busy, self.ended, self.down = [], {}, {}, [], set(), set()
        self.scopes, self.teams, self.rounds = dict(ALL), True, 0

    def ask(self, method, url, token="", data=None, form=None, basic=None, timeout=0, headers=None):
        self.calls.append((method, url, data or form))
        who = "google" if "google" in url else "microsoft" if "microsoft" in url else "zoom"
        if who in self.down:
            raise OSError("down")
        if "revoke" in url:
            self.ended.add(who)
            return {}
        if "/token" in url:
            if form["code" if form["grant_type"] == "authorization_code" else "refresh_token"] == "a-test-from-the-admin-panel":
                good = (basic[1] if basic else form["client_secret"]) == "a-secret"
                raise outside.Refused(400, json.dumps({"error": "invalid_grant" if good else "invalid_client"}))
            if who in self.ended:
                raise outside.Refused(400, '{"error": "invalid_grant"}')
            self.rounds += 1
            claims = base64.urlsafe_b64encode(json.dumps({"email": f"me@{who}.example"}).encode()).decode().rstrip("=")
            return {"access_token": f"access-{who}-{self.rounds}", "refresh_token": f"refresh-{who}-{self.rounds}", "expires_in": 3600,
                    "scope": self.scopes[who], "id_token": f"x.{claims}.y"}
        assert token.startswith(f"access-{who}")
        if url.endswith("/users/me"):
            return {"email": "me@zoom.example"}
        if url.endswith("/freeBusy"):
            return {"calendars": {"primary": {"busy": [{"start": a, "end": b} for a, b in self.busy] if data["timeMin"] < self.busy[0][0] < data["timeMax"] else []}}} if self.busy else {"calendars": {"primary": {}}}
        if "/calendarView" in url:
            return {"value": [{"start": {"dateTime": a[:19] + ".0000000"}, "end": {"dateTime": b[:19] + ".0000000"}, "showAs": kind} for a, b, kind in self.busy]}
        store = self.meetings if who == "zoom" else self.events
        id = urlsplit(url).path.rsplit("/", 1)[1]
        if method == "POST":
            id = f"{who}-{len(self.calls)}" if who != "google" else data["id"]
            if id in store:
                raise outside.Refused(409, "{}")
            store[id] = data
        elif id not in store:
            raise outside.Refused(404, "{}")
        elif method == "DELETE":
            del store[id]
            return {}
        else:
            store[id] = {**store[id], **data}
            if who == "zoom":
                return {}
        out = {"id": id, "join_url": f"https://zoom.example/{id}"}
        if store[id].get("conferenceData"):
            out["hangoutLink"] = "https://meet.google.example/abc"
        if store[id].get("isOnlineMeeting") and self.teams:
            out["onlineMeeting"] = {"joinUrl": "https://teams.example/abc"}
        return out


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(outside, "ask", w.ask)
    monkeypatch.setattr(tasks.sync_appointment, "delay", lambda *a: None)
    from app import services
    real = services.live
    both = lambda: real().model_copy(update={k: v for x in KEYS.values() for k, v in x.items()})
    monkeypatch.setattr(services, "live", both)
    monkeypatch.setattr("app.api.connections.live", both)
    return w


def connect(tenant, provider):
    url = tenant.http.post(f"/api/connections/{provider}/start").json()["url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    r = tenant.http.get(f"/api/connections/{provider}/callback", params={"state": state, "code": "abc"}, follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"]


def meeting_type(tenant, **more):
    tenant.http.get("/api/calendar")
    r = tenant.http.post("/api/services", json={"name": "Call", "minutes": 60, "hours": [[["00:00", "23:00"]]] * 7, "notice_minutes": 0, **more})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def book(tenant, service, start, **more):
    r = tenant.http.post("/api/appointments", json={"key": f"k{start.timestamp()}", "service_id": service, "start": start.isoformat(), "smtp_account_id": str(tenant.account),
                                                    "client_name": "Ravi", "client_email": "ravi@example.org", **more})
    assert r.status_code == 200, r.text
    return UUID(r.json()["id"])


def sync_now():
    with system_session() as s:
        for a in s.scalars(select(Appointment).where(Appointment.sync_at.is_not(None))):
            a.sync_at = now() - timedelta(seconds=1)
        s.commit()
    return [outside.sync(x) for x in outside.due()]


def get(id) -> Appointment:
    with system_session() as s:
        return s.get(Appointment, id)


@pytest.fixture
def soon():
    return (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)


def test_connecting_keeps_the_keys_encrypted_and_out_of_the_app(tenant, world):
    assert connect(tenant, "google").endswith("?done=google")
    with system_session() as s:
        x = s.get(Connection, (tenant.id, "google"))
        assert x.account == "me@google.example" and "refresh" not in x.refresh_enc and decrypt(x.refresh_enc) == "refresh-google-1"
    shown = tenant.http.get("/api/connections")
    assert "access-" not in shown.text and "refresh" not in shown.text and x.refresh_enc not in shown.text
    assert [(r["provider"], r["connected"]) for r in shown.json()] == [("google", True), ("microsoft", False), ("zoom", False)]


def test_a_connection_needs_its_own_fresh_start(tenant, world):
    """A link from someone else, or used before, connects nothing."""
    other = Tenant("Other")
    state = parse_qs(urlsplit(other.http.post("/api/connections/google/start").json()["url"]).query)["state"][0]
    go = lambda who, provider="google", s=state: who.http.get(f"/api/connections/{provider}/callback", params={"state": s, "code": "abc"}, follow_redirects=False).headers["location"]
    assert go(tenant).endswith("problem=old") and go(other).endswith("problem=old")  # the first try used it up
    assert go(tenant, s="made-up").endswith("problem=old")
    state = parse_qs(urlsplit(tenant.http.post("/api/connections/google/start").json()["url"]).query)["state"][0]
    assert go(tenant, "zoom", state).endswith("problem=old")
    assert Client().get("/api/connections/google/callback", params={"state": state, "code": "abc"}).status_code == 401
    world.scopes["google"] = "openid email"
    assert connect(tenant, "google").endswith("problem=scopes")
    with system_session() as s:
        assert s.scalars(select(Connection)).all() == []


def test_one_business_cannot_see_or_end_the_connection_of_another(tenant, world):
    other = Tenant("Other")
    connect(tenant, "zoom")
    assert [x["connected"] for x in other.http.get("/api/connections").json()] == [False] * 3
    assert other.http.delete("/api/connections/zoom").status_code == 404
    assert other.http.put("/api/connections/zoom", json={"use_busy": True, "add_events": True}).status_code == 404
    with tenant_session(other.id) as s:
        assert s.scalars(select(Connection)).all() == []
    r = other.http.post("/api/services", json={"name": "X", "minutes": 30, "ways": [{"kind": "video", "make": "zoom"}]})
    assert r.status_code == 400 and "Connect Zoom first" in r.json()["message"]


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_busy_times_are_not_offered(tenant, world, soon, provider):
    iso = lambda t: t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    world.busy = [[iso(soon), iso(soon + timedelta(hours=2))]] if provider == "google" else [
        [iso(soon), iso(soon + timedelta(hours=2)), "busy"], [iso(soon + timedelta(hours=5)), iso(soon + timedelta(hours=6)), "free"]]
    service = meeting_type(tenant)
    times = lambda: {t[11:16] for t in tenant.http.get("/api/appointments/times", params={"service_id": service, "day": soon.date().isoformat()}).json()["times"]}
    assert "10:00" in times()
    connect(tenant, provider)
    free = times()
    assert not {"09:30", "10:00", "11:30"} & free and {"09:00", "12:00", "15:00"} <= free
    n = len(world.calls)
    times()
    assert len(world.calls) == n  # known for a minute
    with system_session() as s:
        x = s.scalar(select(Connection))
        x.busy_at = None
        s.commit()
    world.down.add(provider)
    assert times() == free  # the other side is down: what we knew still counts
    assert "summary" not in str(x.busy)


def test_the_own_event_does_not_block_moving_it(tenant, world, soon):
    service = meeting_type(tenant)
    connect(tenant, "google")
    id = book(tenant, service, soon)
    iso = lambda t: t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    world.busy = [[iso(soon), iso(soon + timedelta(hours=1))]]
    a = get(id)
    days = Client().get(f"/api/public/appointments/{a.public_token}/times", params={"first": soon.date().isoformat(), "days": 1}).json()["days"]
    assert "10:30" in {t[11:16] for t in days[soon.date().isoformat()]}


@pytest.mark.parametrize("provider, link", [("google", "https://meet.google.example/abc"), ("microsoft", "https://teams.example/abc"), ("zoom", "https://zoom.example/")])
def test_each_meeting_gets_its_own_link_before_the_email_leaves(tenant, world, smtp, soon, provider, link):
    connect(tenant, provider)
    id = book(tenant, meeting_type(tenant, ways=[{"kind": "video", "make": provider}]), soon)
    run_account(tenant.account)
    assert smtp.messages == []  # waits for the link
    assert sync_now() == [True]
    run_account(tenant.account)
    assert len(smtp.messages) == 1 and link.encode() in smtp.messages[0][1].replace(b"=\r\n", b"")
    a = get(id)
    assert a.way["link"].startswith(link) and a.sync_at is None and a.sync_problem == ""
    store = world.meetings if provider == "zoom" else world.events
    assert len(store) == 1
    assert tenant.http.post(f"/api/appointments/{id}/move", json={"start": (soon + timedelta(days=1)).isoformat()}).status_code == 200
    sync_now()
    assert len(store) == 1 and (soon + timedelta(days=1)).astimezone(UTC).strftime("%Y-%m-%dT%H") in json.dumps(store) and get(id).way["link"] == a.way["link"]
    run_account(tenant.account)
    assert tenant.http.post(f"/api/appointments/{id}/cancel", json={}).status_code == 200
    sync_now()
    assert store == {} and get(id).outside == {} and get(id).sync_at is None
    run_account(tenant.account)
    assert len(smtp.messages) == 3  # confirmed, moved, cancelled, and nothing twice


def test_when_the_other_side_is_down_the_email_leaves_and_the_link_follows(tenant, world, smtp, soon):
    connect(tenant, "zoom")
    id = book(tenant, meeting_type(tenant, ways=[{"kind": "video", "make": "zoom"}]), soon)
    world.down.add("zoom")
    assert sync_now() == [False] and "could not be reached" in get(id).sync_problem and get(id).sync_at > now()
    with system_session() as s:  # the three minutes are over
        for x in s.scalars(select(Send).where(Send.kind == "booking")):
            assert now() < x.not_before < now() + timedelta(minutes=4)
            x.not_before = now()
        s.commit()
    run_account(tenant.account)
    assert len(smtp.messages) == 1 and b"We will send you the link" in smtp.messages[0][1]
    world.down.clear()
    assert sync_now() == [True]
    run_account(tenant.account)
    assert len(smtp.messages) == 2 and b"https://zoom.example/" in smtp.messages[1][1] and b"has changed" in smtp.messages[1][1]
    assert len(world.meetings) == 1 and get(id).sync_problem == ""


def test_an_account_without_teams_says_so(tenant, world, smtp, soon):
    world.teams = False
    connect(tenant, "microsoft")
    id = book(tenant, meeting_type(tenant, ways=[{"kind": "video", "make": "microsoft"}]), soon)
    assert sync_now() == [True]  # nobody waits for a link that will not come
    assert "cannot make Teams links" in get(id).sync_problem and len(world.events) == 1
    run_account(tenant.account)
    assert len(smtp.messages) == 1
    tenant.http.post(f"/api/appointments/{id}/cancel", json={})
    sync_now()
    assert world.events == {}


def test_trying_again_never_makes_a_second_google_event(tenant, world, soon):
    connect(tenant, "google")
    id = book(tenant, meeting_type(tenant), soon)
    sync_now()
    with system_session() as s:  # as if the worker stopped before it could write down what it did
        a = s.get(Appointment, id)
        a.outside, a.sync_at = {}, now()
        s.commit()
    sync_now()
    assert list(world.events) == [id.hex] and get(id).sync_problem == ""
    event = world.events[id.hex]
    assert event["summary"] == "Call: Ravi" and "attendees" not in event  # the client is told only by our own email


def test_the_choices_are_followed(tenant, world, soon):
    id = book(tenant, meeting_type(tenant), soon)
    connect(tenant, "google")
    sync_now()
    assert len(world.events) == 1  # what was booked before goes in too
    put = lambda **x: tenant.http.put("/api/connections/google", json={"use_busy": True, "add_events": True, **x})
    assert put(add_events=False).status_code == 200
    sync_now()
    assert world.events == {} and get(id).outside == {}
    world.busy = [[soon.astimezone(UTC).isoformat(), (soon + timedelta(hours=8)).astimezone(UTC).isoformat()]]
    assert put(use_busy=False).status_code == 200
    service = tenant.http.get("/api/calendar").json()["services"][0]["id"]
    tenant.http.post(f"/api/appointments/{id}/cancel", json={})
    assert any("T10:00" in t for t in tenant.http.get("/api/appointments/times", params={"service_id": service, "day": soon.date().isoformat()}).json()["times"])


def test_a_connection_that_ended_is_told_once_and_can_come_back(tenant, world, soon, outbox):
    connect(tenant, "google")
    with system_session() as s:
        s.scalar(select(Connection)).expires_at = now()
        s.commit()
    world.ended.add("google")
    id = book(tenant, meeting_type(tenant), soon)
    sync_now()
    outside.refresh_busy(tenant.id, 0)
    assert [x[1] for x in outbox if "no longer connected" in x[1]] == ["Google Calendar is no longer connected"]
    assert "not connected any more" in get(id).sync_problem and tenant.http.get("/api/connections").json()[0]["problem"]
    world.ended.clear()
    connect(tenant, "google")
    sync_now()
    assert len(world.events) == 1 and get(id).sync_problem == ""


def test_zoom_gives_a_new_refresh_key_each_time(tenant, world):
    connect(tenant, "zoom")
    for n in (2, 3):
        with system_session() as s:
            s.scalar(select(Connection)).expires_at = now()
            s.commit()
        outside._access(outside.settings().model_copy(update=KEYS["zoom"]), tenant.id, "zoom")
        assert [c for c in world.calls if "/token" in c[1]][-1][2]["refresh_token"] == f"refresh-zoom-{n - 1}"


def test_an_account_in_use_cannot_be_disconnected(tenant, world):
    connect(tenant, "zoom")
    id = meeting_type(tenant, ways=[{"kind": "video", "make": "zoom"}])
    r = tenant.http.delete("/api/connections/zoom")
    assert r.status_code == 409 and "Call" in r.json()["message"]
    assert tenant.http.put(f"/api/services/{id}", json={"name": "Call", "minutes": 60, "ways": [{"kind": "phone"}]}).status_code == 200
    assert tenant.http.delete("/api/connections/zoom").status_code == 200 and "zoom" in world.ended
    assert not tenant.http.get("/api/connections").json()[2]["connected"]


def test_visitors_never_see_the_link_before_booking(tenant, world):
    connect(tenant, "zoom")
    assert api._shown_ways([{"kind": "video", "link": "https://x.example", "make": "zoom"}]) == [{"kind": "video", "make": "zoom"}]


def test_the_admin_saves_keys_that_work(admin, world):
    r = admin.put("/api/admin/services/google", json={"google_client_id": "123-abc.apps.googleusercontent.com", "google_client_secret": "wrong"})
    assert r.status_code == 400 and r.json()["field"] == "google_client_secret"
    r = admin.put("/api/admin/services/google", json={"google_client_id": "123-abc.apps.googleusercontent.com", "google_client_secret": "a-secret"})
    assert r.status_code == 200 and "a-secret" not in r.text
    assert r.json()["addresses"]["google"] == "http://localhost:3000/api/connections/google/callback"
