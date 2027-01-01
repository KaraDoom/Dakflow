"""Calendars and video rooms of other companies: Google, Microsoft and Zoom.

A business connects its own account. Clivoy reads only when that calendar is busy, puts appointments in it, and
makes a video link for each meeting. Every change to an appointment sets `sync_at`, and a worker then brings the
other side in line. If that fails, the appointment in Clivoy stands and the worker tries again.
"""
import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, update

from .config import Settings, limits, settings
from .db import system_session
from .errors import Problem
from .models import Appointment, Business, Connection, Send, Service
from .security import decrypt, encrypt
from .timeutil import now

log = logging.getLogger(__name__)
HOLD = timedelta(minutes=3)  # a confirmation waits this long for its video link, and then leaves without it
MOST_TRIES = 8
CHUNK = timedelta(days=60)  # of busy times in one question
AGAIN = "The connection has ended. Connect the account again."


@dataclass(frozen=True)
class Provider:
    name: str
    video: str
    authorize: str
    token: str
    revoke: str
    scopes: tuple[str, ...]
    needs: tuple[str, ...]  # without these the connection is of no use
    calendar: bool = True
    extra: dict = field(default_factory=dict)


GOOGLE, GRAPH, ZOOM = "https://www.googleapis.com/calendar/v3", "https://graph.microsoft.com/v1.0/me", "https://api.zoom.us/v2"
_g = "https://www.googleapis.com/auth/calendar"
PROVIDERS = {
    "google": Provider("Google Calendar", "Google Meet", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
                       "https://oauth2.googleapis.com/revoke", ("openid", "email", f"{_g}.events.owned", f"{_g}.freebusy"),
                       (f"{_g}.events.owned", f"{_g}.freebusy"), extra={"access_type": "offline", "prompt": "consent"}),
    "microsoft": Provider("Outlook", "Microsoft Teams", "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
                          "https://login.microsoftonline.com/common/oauth2/v2.0/token", "",
                          ("openid", "email", "offline_access", "https://graph.microsoft.com/Calendars.ReadWrite"), ("Calendars.ReadWrite",),
                          extra={"prompt": "select_account"}),
    "zoom": Provider("Zoom", "Zoom", "https://zoom.us/oauth/authorize", "https://zoom.us/oauth/token", "https://zoom.us/oauth/revoke",
                     (), ("meeting:write:meeting", "meeting:update:meeting", "meeting:delete:meeting", "user:read:user"), calendar=False),  # Zoom takes the scopes from the app's own page
}


class Refused(Exception):
    """The other side answered, but not with what we asked for."""

    def __init__(self, status: int, body: str):
        self.status = status
        try:
            self.body = json.loads(body)
        except ValueError:
            self.body = {}
        if not isinstance(self.body, dict):
            self.body = {}
        super().__init__(f"{status} {body[:300]}")


class Ended(Exception):
    """The business, or the other side, took the permission back."""


def place(url: str) -> str:
    """The real address, or the stand-in server of a test copy."""
    test = settings().outside_test_url
    return f"{test}/{url.removeprefix('https://')}" if test else url


def ask(method: str, url: str, token: str = "", data: dict | None = None, form: dict | None = None, basic: tuple | None = None,
        timeout: int = 15, headers: dict | None = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "Clivoy", **(headers or {})}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if basic:
        headers["Authorization"] = "Basic " + base64.b64encode(":".join(basic).encode()).decode()
    if data is not None:
        body, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
    if form is not None:
        body, headers["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    try:
        with urllib.request.urlopen(urllib.request.Request(place(url), body, headers, method=method), timeout=timeout) as r:
            text = r.read(5_000_000)
    except urllib.error.HTTPError as e:
        raise Refused(e.code, e.read(20_000).decode(errors="replace")) from None
    return json.loads(text) if text.strip() else {}


# --- Keys and connecting ------------------------------------------------------------------

def keys(c: Settings, provider: str) -> tuple[str, str]:
    return getattr(c, f"{provider}_client_id"), getattr(c, f"{provider}_client_secret")


def redirect_url(provider: str) -> str:
    return f"{settings().public_url}/api/connections/{provider}/callback"


def _token(c: Settings, provider: str, form: dict, timeout: int = 15) -> dict:
    id, secret = keys(c, provider)
    if provider == "zoom":
        return ask("POST", PROVIDERS[provider].token, form=form, basic=(id, secret), timeout=timeout)
    return ask("POST", PROVIDERS[provider].token, form={**form, "client_id": id, "client_secret": secret}, timeout=timeout)


def check_keys(c: Settings, provider: str) -> None:
    """Ask for a token with a code that cannot be right. The answer shows whether the keys are."""
    try:
        _token(c, provider, {"grant_type": "authorization_code", "code": "a-test-from-the-admin-panel", "redirect_uri": redirect_url(provider)})
    except Refused as e:
        if e.status >= 500:
            raise Problem("Not saved, because the other side has a problem. Try again in a minute.", 503)
        if e.body.get("error") in ("invalid_client", "unauthorized_client"):
            raise Problem("These keys are not known there. Copy both again.", field=f"{provider}_client_secret")
    except (OSError, ValueError):
        raise Problem("Not saved, because the other side could not be reached. Try again in a minute.", 503)


def connect_url(c: Settings, provider: str, state: str) -> str:
    p = PROVIDERS[provider]
    query = {"response_type": "code", "client_id": keys(c, provider)[0], "redirect_uri": redirect_url(provider), "state": state, **p.extra}
    if p.scopes:
        query["scope"] = " ".join(p.scopes)
    return f"{place(p.authorize)}?{urllib.parse.urlencode(query)}"


def _name_in(token: str) -> str:
    """The address in an id_token. It came straight from the other side over TLS, so its signature is not checked."""
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return str(claims.get("email") or claims.get("preferred_username") or "")
    except (IndexError, ValueError):
        return ""


def finish_connecting(c: Settings, business_id: UUID, provider: str, code: str) -> str:
    """Returns the name of the account. Problems are for the person who pressed the button."""
    p = PROVIDERS[provider]
    try:
        t = _token(c, provider, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_url(provider)})
        account = _name_in(t.get("id_token", "")) if p.calendar else str(ask("GET", f"{ZOOM}/users/me", t["access_token"]).get("email", ""))
        given = t.get("scope", "")
        if any(x not in given for x in p.needs):
            raise Problem(f"{p.name} did not give Clivoy every permission. Connect again and tick every box.")
        values = {"account": account[:320] or p.name, "refresh_enc": encrypt(t["refresh_token"]), "access_enc": encrypt(t["access_token"]),
                  "expires_at": now() + timedelta(seconds=int(t["expires_in"])), "busy": [], "busy_at": None, "problem": ""}
    except (Refused, OSError, ValueError, KeyError) as e:
        log.warning("connecting %s failed: %s", provider, type(e).__name__ if isinstance(e, KeyError) else e)
        raise Problem(f"{p.name} could not be connected. Try again.")
    with system_session() as s:
        x = s.get(Connection, (business_id, provider), with_for_update=True)
        if not x:
            x = Connection(business_id=business_id, provider=provider, use_busy=p.calendar, add_events=p.calendar)
            s.add(x)
        for k, v in values.items():
            setattr(x, k, v)
        s.flush()
        sync_all(s, business_id)
        s.commit()
    return values["account"]


def sync_all(s, business_id: UUID) -> None:
    """Bring every appointment that is still ahead in line, for example after connecting an account."""
    s.execute(update(Appointment).where(Appointment.business_id == business_id, Appointment.status.in_(["booked", "confirmed"]),
                                        Appointment.starts_at > now()).values(sync_at=now(), sync_tries=0, sync_problem=""))


def disconnect(c: Settings, x: Connection) -> None:
    """Tell the other side too. If that does not work, our copy of the permission is deleted anyway."""
    p = PROVIDERS[x.provider]
    if p.revoke:
        try:
            ask("POST", p.revoke, form={"token": decrypt(x.refresh_enc if x.provider == "google" else x.access_enc)},
                basic=keys(c, x.provider) if x.provider == "zoom" else None, timeout=8)
        except (Refused, OSError, ValueError) as e:
            log.warning("revoking %s failed: %s", x.provider, e)


def _broken(s, x: Connection) -> None:
    """Once, until it works again."""
    if x.problem:
        return
    x.problem = AGAIN
    name, biz = PROVIDERS[x.provider].name, s.get_one(Business, x.business_id)
    s.commit()
    from .api.common import start_task
    from .tasks import system_email
    start_task(system_email, biz.email, f"{name} is no longer connected",
               f"Hello {biz.name},\n\n{name} does not let Clivoy in any more. Bookings still work, but Clivoy does not see new busy times there "
               f"and makes no new events or video links.\n\nConnect it again here:\n{settings().public_url}/app/appointments/settings/connections\n")


def _access(c: Settings, business_id: UUID, provider: str, timeout: int = 15) -> str:
    """A key that works now. The row stays locked while a new one is fetched, because Zoom gives a new refresh token
    each time and the old one ends."""
    with system_session() as s:
        x = s.get(Connection, (business_id, provider), with_for_update=True)
        if not x or x.problem:
            raise Ended
        if x.expires_at > now() + timedelta(minutes=1):
            return decrypt(x.access_enc)
        try:
            t = _token(c, provider, {"grant_type": "refresh_token", "refresh_token": decrypt(x.refresh_enc)}, timeout)
        except Refused as e:
            if e.body.get("error") in ("invalid_grant", "interaction_required", "consent_required"):
                _broken(s, x)
                raise Ended from None
            raise
        x.access_enc, x.expires_at = encrypt(t["access_token"]), now() + timedelta(seconds=int(t["expires_in"]))
        if t.get("refresh_token"):
            x.refresh_enc = encrypt(t["refresh_token"])
        s.commit()
        return t["access_token"]


def _renew(business_id: UUID, provider: str, e: Exception) -> None:
    """The key did not work before its time was over, so the next try gets a new one."""
    if isinstance(e, Refused) and e.status == 401:
        with system_session() as s:
            s.execute(update(Connection).where(Connection.business_id == business_id, Connection.provider == provider).values(expires_at=now()))
            s.commit()


# --- Busy times ---------------------------------------------------------------------------

_iso = lambda t: t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _google_busy(token: str, first: datetime, last: datetime) -> list[list[str]]:
    out = []
    while first < last:
        end = min(first + CHUNK, last)
        d = ask("POST", f"{GOOGLE}/freeBusy", token, {"timeMin": _iso(first), "timeMax": _iso(end), "items": [{"id": "primary"}]}, timeout=6)
        mine = d["calendars"]["primary"]
        if mine.get("errors"):
            raise Refused(500, "the calendar could not be read")
        out += [[x["start"], x["end"]] for x in mine.get("busy", [])]
        first = end
    return out


def _microsoft_busy(token: str, first: datetime, last: datetime) -> list[list[str]]:
    url = f"{GRAPH}/calendarView?" + urllib.parse.urlencode({"startDateTime": _iso(first), "endDateTime": _iso(last), "$select": "start,end,showAs,isCancelled", "$top": 500})
    out = []
    for _ in range(10):
        d = ask("GET", url, token, timeout=6, headers={"Prefer": 'outlook.timezone="UTC"'})
        # Graph writes UTC times with seven decimals and no zone.
        out += [[x["start"]["dateTime"][:19] + "Z", x["end"]["dateTime"][:19] + "Z"] for x in d["value"]
                if x.get("showAs") not in ("free", "workingElsewhere") and not x.get("isCancelled")]
        url = d.get("@odata.nextLink", "")
        if not url:
            break
        if not url.startswith("https://graph.microsoft.com/"):
            raise Refused(500, "unexpected next page")
    return out


def refresh_busy(business_id: UUID, older_than: int) -> None:
    """Read the connected calendars again if what we know is older than this many seconds. It never fails: then the
    times from before count."""
    with system_session() as s:
        # The first one here takes the work, so many visitors at once do not all ask.
        due = list(s.scalars(update(Connection).where(
            Connection.business_id == business_id, Connection.provider != "zoom", Connection.use_busy, Connection.problem == "",
            Connection.busy_at.is_(None) | (Connection.busy_at < now() - timedelta(seconds=older_than)))
            .values(busy_at=now()).returning(Connection.provider)))
        days = s.scalar(select(func.max(Service.days_ahead)).where(Service.business_id == business_id, Service.active)) if due else None
        s.commit()
    if not due:
        return
    from .services import live
    c, first = live(), now() - timedelta(hours=1)
    last = first + timedelta(days=min(max(days or 0, limits()["booking_days_ahead"]), 365) + 2)
    for provider in due:
        try:
            busy = (_google_busy if provider == "google" else _microsoft_busy)(_access(c, business_id, provider, 6), first, last)
        except Ended:
            continue
        except (Refused, OSError, ValueError, KeyError) as e:
            _renew(business_id, provider, e)
            log.warning("busy times of %s not read: %s", provider, e)
            continue
        with system_session() as s:
            s.execute(update(Connection).where(Connection.business_id == business_id, Connection.provider == provider).values(busy=busy))
            s.commit()


def busy(s, business_id: UUID, start: datetime, end: datetime, skip: Appointment | None = None) -> list[tuple[datetime, datetime]]:
    """Busy times in the connected calendars. The event of `skip` is in there too, so its own time is taken out."""
    out = []
    for rows in s.scalars(select(Connection.busy).where(Connection.business_id == business_id, Connection.use_busy)):
        for a, b in rows:
            a, b = datetime.fromisoformat(a), datetime.fromisoformat(b)
            parts = [(a, b)]
            if skip and skip.starts_at < b and skip.ends_at > a:
                parts = [(a, skip.starts_at), (skip.ends_at, b)]
            out += [(x, y) for x, y in parts if x < y and x < end and y > start]
    return out


# --- Events and video links ---------------------------------------------------------------

def touch(s, a: Appointment) -> bool:
    """Something changed that the other side must know. Returns whether an email should wait for the video link."""
    if a.status == "pending" or not (a.outside or s.scalar(select(Connection.provider).where(Connection.business_id == a.business_id).limit(1))):
        return False
    a.sync_at, a.sync_tries, a.sync_problem = now(), 0, ""
    return needs_link(a)


def needs_link(a: Appointment) -> bool:
    return a.way["kind"] == "video" and bool(a.way.get("make")) and not a.way.get("link") and a.status in ("booked", "confirmed")


def _gone(e: Refused) -> bool:
    return e.status in (404, 410)


def _google(token: str, a: Appointment, text: dict, old: str, delete: bool, make: bool) -> tuple[str, str]:
    id = a.id.hex  # our own id, so trying again never makes a second event
    url = f"{GOOGLE}/calendars/primary/events"
    if delete:
        ask("DELETE", f"{url}/{id}?sendUpdates=none", token)
        return "", ""
    body = {"summary": text["title"], "description": text["about"], "location": text["where"], "status": "confirmed",
            "start": {"dateTime": _iso(a.starts_at)}, "end": {"dateTime": _iso(a.ends_at)}}
    if make:
        body["conferenceData"] = {"createRequest": {"requestId": id, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    query = "?conferenceDataVersion=1&sendUpdates=none"
    try:
        d = ask("PATCH", f"{url}/{id}{query}", token, body) if old else ask("POST", url + query, token, {**body, "id": id})
    except Refused as e:
        if old and _gone(e):
            d = ask("POST", url + query, token, {**body, "id": id})
        elif not old and e.status == 409:
            d = ask("PATCH", f"{url}/{id}{query}", token, body)
        else:
            raise
    return id, d.get("hangoutLink", "")


def _microsoft(token: str, a: Appointment, text: dict, old: str, delete: bool, make: bool) -> tuple[str, str]:
    url = f"{GRAPH}/events"
    if delete:
        ask("DELETE", f"{url}/{urllib.parse.quote(old, safe='')}", token)
        return "", ""
    body = {"subject": text["title"], "location": {"displayName": text["where"]},
            "start": {"dateTime": _iso(a.starts_at)[:-1], "timeZone": "UTC"}, "end": {"dateTime": _iso(a.ends_at)[:-1], "timeZone": "UTC"}}
    if make:
        body |= {"isOnlineMeeting": True, "onlineMeetingProvider": "teamsForBusiness"}
    new = {**body, "body": {"contentType": "text", "content": text["about"]}, "transactionId": str(a.id)}  # the same id never makes a second event
    d = None
    if old:
        try:  # without the text: changing it would remove the Teams details from the event
            d = ask("PATCH", f"{url}/{urllib.parse.quote(old, safe='')}", token, body)
        except Refused as e:
            if not _gone(e):
                raise
            new["transactionId"] = f"{a.id}-{a.sequence}"
    d = d or ask("POST", url, token, new)
    return d["id"], (d.get("onlineMeeting") or {}).get("joinUrl", "")


def _zoom(token: str, a: Appointment, text: dict, old: str, delete: bool, make: bool) -> tuple[str, str]:
    url = f"{ZOOM}/meetings/{urllib.parse.quote(old, safe='')}"
    if delete:
        ask("DELETE", url, token)
        return "", ""
    body = {"topic": text["topic"], "start_time": _iso(a.starts_at), "duration": int((a.ends_at - a.starts_at).total_seconds() // 60), "timezone": "UTC"}
    if old:
        try:
            ask("PATCH", url, token, body)
            return old, ""
        except Refused as e:
            if not _gone(e):
                raise
    d = ask("POST", f"{ZOOM}/users/me/meetings", token, {**body, "type": 2})
    return str(d["id"]), d["join_url"]


DO = {"google": _google, "microsoft": _microsoft, "zoom": _zoom}


def _texts(a: Appointment, biz: Business) -> dict:
    from .messages import way_lines
    w = a.way
    where = {"video": w.get("link", ""), "client_place": w.get("address", ""), "phone": w.get("phone") or a.client_phone}.get(w["kind"]) or way_lines(a, biz)[0]
    return {"title": f"{a.service_name}: {a.client_name}", "topic": f"{a.service_name} with {biz.name}"[:200], "where": where,
            "about": "\n".join(x for x in (a.client_name, a.client_email, a.client_phone, "", f"Open in Clivoy: {settings().public_url}/app/appointments/{a.id}") if x or x == "")}


def due() -> list[UUID]:
    with system_session() as s:
        return list(s.scalars(select(Appointment.id).where(Appointment.sync_at <= now()).order_by(Appointment.sync_at).limit(50)))


def sync(id: UUID) -> bool:
    """Bring the other side in line with one appointment. Returns whether an email may now leave."""
    with system_session() as guard:
        # One worker at a time for each appointment. The lock ends with this session.
        if not guard.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(f"sync:{id}", 0)))):
            return False
        return _sync(id)


def _sync(id: UUID) -> bool:
    with system_session() as s:
        a = s.get(Appointment, id)
        if not a or not a.sync_at:
            return False
        seen, biz = a.sync_at, s.get_one(Business, a.business_id)
        have = {x.provider: (x.account, x.add_events) for x in s.scalars(select(Connection).where(Connection.business_id == biz.id))}
        s.expunge_all()
    from .services import live
    c, outside, want = live(), dict(a.outside), a.status in ("booked", "confirmed") and a.ends_at > now()
    make = a.way.get("make", "") if a.way["kind"] == "video" else ""
    link, problem, again = a.way.get("link", ""), "", False
    if want and make and not link and make not in have:
        problem = f"{PROVIDERS[make].name} is not connected, so there is no video link."
    # The one that makes the link goes first, so the other calendar gets the link too.
    for provider in sorted(have, key=lambda x: x != make):
        account, add = have[provider]
        old = outside.get(provider) or {}
        old = old.get("id", "") if old.get("account") == account else ""
        on = want and (provider == make or add)
        if not on and not old:
            continue
        name = PROVIDERS[provider].name
        try:
            a.way = {**a.way, **({"link": link} if make else {})}
            new, got = DO[provider](_access(c, biz.id, provider), a, _texts(a, biz), old, not on, on and provider == make and not link)
            link = link or (got if provider == make else "")
            outside[provider] = {"id": new, "account": account}
            if on and provider == make and not link:
                again = make != "microsoft"
                problem = f"{PROVIDERS[make].video} has not given a link yet." if again else (
                    "This Microsoft account cannot make Teams links. That needs Microsoft 365 for work or school.")
        except Ended:
            problem = f"{name} is not connected any more."
        except Refused as e:
            if not on and _gone(e):
                outside.pop(provider, None)
                continue
            log.warning("appointment %s not synced with %s: %s", id, provider, e)
            problem = f"{name} did not accept the change."
            _renew(biz.id, provider, e)
            again = again or e.status in (401, 403, 409, 429) or e.status >= 500
        except (OSError, ValueError, KeyError) as e:
            log.warning("appointment %s not synced with %s: %s", id, provider, e)
            again, problem = True, f"{name} could not be reached."
        if not on and not problem:
            outside.pop(provider, None)
    return _save(id, seen, outside, make, link, problem, again)


def _save(id: UUID, seen: datetime, outside: dict, make: str, link: str, problem: str, again: bool) -> bool:
    from . import ledger, scheduling
    with system_session() as s:
        business_id = s.scalar(select(Appointment.business_id).where(Appointment.id == id))
        if not business_id:
            return False  # the customer was deleted
        ledger.lock_business(s, business_id)
        a = s.get_one(Appointment, id, populate_existing=True)
        a.outside, send = outside, False
        if link and needs_link(a) and a.way["make"] == make:
            a.way = {**a.way, "link": link}
            send = scheduling.link_ready(s, a)
        if a.sync_at != seen:  # it changed meanwhile, so go round once more
            s.commit()
            return send
        a.sync_tries += 1
        a.sync_problem = problem
        a.sync_at = now() + timedelta(minutes=min(2 ** (a.sync_tries - 1), 60)) if again and a.sync_tries < MOST_TRIES else None
        if not a.sync_at and needs_link(a):  # there will be no link, so nobody has to wait for it
            send = release(s, a)
        # Our own event is in there now, so read the busy times again next time.
        s.execute(update(Connection).where(Connection.business_id == business_id).values(busy_at=None))
        s.commit()
        return send


def release(s, a: Appointment) -> bool:
    return bool(s.execute(update(Send).where(Send.appointment_id == a.id, Send.status == "queued", Send.kind != "reminder",
                                             Send.not_before.is_not(None)).values(not_before=None).returning(Send.id)).all())
