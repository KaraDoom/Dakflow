"""Each business has its own time zone. India, New York and London stand for no clock change, and two different ones."""
from datetime import UTC, date, datetime, time, timedelta
from email import message_from_bytes, policy
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, select, text

from app import scheduling, timeutil
from app.config import settings
from app.db import system_session, tenant_session
from app.errors import Problem
from app.models import Appointment, Business, Calendar, Invitation, Invoice, ProposalVersion, Service, User
from app.sender import run_account
from app.timeutil import moment_of, now, read_zone, zone_label, zones
from conftest import OWNER, PASSWORD, Client, Tenant
from test_app import PAY, link_token
from test_appointments import ALWAYS, form, make_shop, visit
from test_invitations import answer, create, mail
from test_proposals import get as proposal, make, out, page

NEW_YORK, LONDON, INDIA = "America/New_York", "Europe/London", "Asia/Kolkata"
WINTER, SUMMER = datetime(2028, 1, 12, 12, tzinfo=UTC), datetime(2028, 7, 12, 12, tzinfo=UTC)


def texts(smtp) -> list[str]:
    return [message_from_bytes(raw, policy=policy.default).get_body(("plain",)).get_content() for _, raw in smtp.messages]


def freeze(monkeypatch, moment):
    """Only the parts that decide the day or the free times."""
    for m in (timeutil, scheduling):
        monkeypatch.setattr(m, "now", lambda: moment)


# --- Names ---------------------------------------------------------------------------------

def test_names_and_differences():
    assert zone_label(INDIA, WINTER) == "India time" and zone_label("UTC", WINTER) == "UTC"
    assert zone_label(NEW_YORK, WINTER) == "New York time, GMT-5" and zone_label(NEW_YORK, SUMMER) == "New York time, GMT-4"
    assert zone_label(LONDON, WINTER) == "London time, GMT" and zone_label(LONDON, SUMMER) == "London time, GMT+1"
    assert zone_label("Asia/Kathmandu", WINTER) == "Kathmandu time, GMT+5:45"
    assert zone_label("America/St_Johns", WINTER) == "St Johns time, GMT-3:30"


def test_every_zone_in_the_list_works_and_old_names_are_understood():
    names, old = zones()
    assert len(names) > 400 and {INDIA, NEW_YORK, LONDON, "UTC"} <= set(names) and "Asia/Calcutta" not in names
    for name in [*names, *old]:
        zone_label(read_zone(name), WINTER)
    assert read_zone("Asia/Calcutta") == INDIA and read_zone("Europe/Kiev") == "Europe/Kyiv"
    assert read_zone("Asia/Katmandu") == "Asia/Kathmandu" and read_zone("US/Eastern") == NEW_YORK and read_zone("Etc/UTC") == "UTC"
    for bad in ("", "Mars/Base", "../../etc/passwd", "asia/kolkata", "EST5EDT+1"):
        with pytest.raises(ValueError):
            read_zone(bad)


# --- Choosing ------------------------------------------------------------------------------

def test_new_business_chooses_with_its_first_password_only(admin, outbox):
    admin.post("/api/admin/customers", json={"name": "Hudson Books", "email": "h@example.com", "payment": PAY})
    me, zone = Client(), lambda: me.get("/api/me").json()["timezone"]
    assert "?new=1#" in outbox[-1][2]
    first = {"token": link_token(outbox[-1]), "password": PASSWORD}
    assert me.post("/api/auth/set-password", json=first | {"timezone": "Mars/Base"}).status_code == 422
    assert me.post("/api/auth/set-password", json=first | {"timezone": "US/Eastern"}).status_code == 200
    me.post("/api/auth/login", json={"email": "h@example.com", "password": PASSWORD})
    assert zone() == NEW_YORK
    # A forgotten password is not a reason to move the business.
    me.post("/api/auth/forgot", json={"email": "h@example.com"})
    assert "?new=1" not in outbox[-1][2]
    me.post("/api/auth/set-password", json={"token": link_token(outbox[-1]), "password": PASSWORD, "timezone": LONDON})
    me.post("/api/auth/login", json={"email": "h@example.com", "password": PASSWORD})
    assert zone() == NEW_YORK


def test_first_password_without_a_zone_means_india(admin, outbox):
    admin.post("/api/admin/customers", json={"name": "Hudson Books", "email": "h@example.com", "payment": PAY})
    assert Client().post("/api/auth/set-password", json={"token": link_token(outbox[-1]), "password": PASSWORD}).status_code == 200
    with system_session() as s:
        assert s.scalar(select(Business.timezone).join(User).where(User.email == "h@example.com")) == INDIA


def test_settings_keep_the_zone_when_it_is_not_sent_and_refuse_a_wrong_one(tenant):
    tenant.zone(LONDON)
    body = {"name": "A", "email": tenant.email, "next_invoice_number": 1}
    assert tenant.http.put("/api/settings", json=body).status_code == 200
    d = tenant.http.get("/api/settings").json()
    assert d["timezone"] == LONDON and LONDON in d["timezones"] and d["coming_appointments"] == 0
    r = tenant.http.put("/api/settings", json=body | {"timezone": "Mars/Base"})
    assert r.status_code == 422 and r.json()["field"] == "timezone" and "Choose a time zone" in r.json()["message"]


def test_one_business_cannot_see_or_change_the_zone_of_another(smtp):
    a, b = make_shop(smtp.port), make_shop(smtp.port)
    a.zone(NEW_YORK)
    assert b.http.get("/api/me").json()["timezone"] == INDIA == b.http.get("/api/calendar").json()["timezone"]
    with tenant_session(b.id) as s:
        assert s.execute(text("UPDATE businesses SET timezone = 'UTC' WHERE id = :a"), {"a": a.id}).rowcount == 0
    with system_session() as s:
        assert s.get_one(Business, a.id).timezone == NEW_YORK
    assert Client().get("/api/settings").status_code == 401


# --- What clients see ----------------------------------------------------------------------

@pytest.mark.parametrize("zone,winter,summer", [
    (INDIA, "India time", "India time"), (NEW_YORK, "New York time, GMT-5", "New York time, GMT-4"), (LONDON, "London time, GMT", "London time, GMT+1")])
def test_every_email_names_the_zone_of_the_business(smtp, zone, winter, summer):
    shop = make_shop(smtp.port)
    shop.zone(zone)
    year = now().year + 1
    for month, label in ((1, winter), (7, summer)):
        smtp.messages.clear()
        at = datetime(year, month, 12, 10, 0)  # as the forms send it: the clock of the business, without a zone
        assert form(shop, at, email=f"m{month}@example.org").status_code == 200
        id, token = create(shop, starts_at=at.isoformat())
        assert mail(shop, id, f"guest{month}@example.org").status_code == 200
        run_account(shop.account)
        sent = texts(smtp)
        assert len(sent) == 2 and all(f"10:00 am ({label})" in x for x in sent), sent
        shown = Client().get(f"/api/public/invitations/{token}").json()
        assert shown["timezone"] == zone and datetime.fromisoformat(shown["starts_at"]) == at.replace(tzinfo=ZoneInfo(zone))
    smtp.messages.clear()
    token = out(shop, make(shop, expires_on=f"{year}-07-10"))
    assert f"Open until 10 Jul {year}, end of day ({summer})" in texts(smtp)[0]
    assert page(token).json()["sheet"]["timezone"] == zone
    with system_session() as s:
        ends = s.scalar(select(ProposalVersion.expires_at).where(ProposalVersion.public_token == token))
        assert ends == datetime(year, 7, 11, tzinfo=ZoneInfo(zone))


def test_proposal_pdf_names_the_zone(tenant, monkeypatch):
    from app import render
    seen, real = [], render.HTML
    monkeypatch.setattr(render, "HTML", lambda string, **kw: seen.append(string) or real(string=string, **kw))
    tenant.zone(NEW_YORK)
    tenant.http.get(f"/api/proposals/{make(tenant)}/pdf")
    assert "end of day (New York time, GMT-" in seen[0]


def test_guest_list_file_uses_the_zone(tenant):
    tenant.zone(NEW_YORK)
    id, token = create(tenant)
    answer(token)
    at = datetime.fromisoformat(tenant.http.get(f"/api/invitations/{id}/guests").json()["rows"][0]["at"])
    assert f"{at.astimezone(ZoneInfo(NEW_YORK)):%d/%m/%Y %H:%M}" in tenant.http.get(f"/api/invitations/{id}/guests.csv").text


# --- Changing the zone later ---------------------------------------------------------------

def test_change_keeps_every_real_moment(smtp):
    shop = make_shop(smtp.port)
    at = datetime(now().year + 1, 1, 12, 10, 0)
    appointment = form(shop, at).json()["id"]
    invitation, invited = create(shop, starts_at=at.isoformat())
    sent, draft = make(shop), make(shop)
    token = out(shop, sent)
    with system_session() as s:
        ends = s.scalar(select(ProposalVersion.expires_at).where(ProposalVersion.public_token == token))
    shop.zone(LONDON)
    assert shop.http.get("/api/settings").json()["coming_appointments"] == 1
    # The appointment shows in the new zone, at the same moment.
    d = shop.http.get(f"/api/appointments/{appointment}").json()
    assert d["timezone"] == LONDON and datetime.fromisoformat(d["starts_at"]) == at.replace(tzinfo=ZoneInfo(INDIA))
    # The invitation and the sent proposal keep the zone that clients already saw.
    assert Client().get(f"/api/public/invitations/{invited}").json()["timezone"] == INDIA
    edit = {"title": "Studio opening", "place": "Baner", "starts_at": at.replace(hour=18).isoformat()}
    assert shop.http.put(f"/api/invitations/{invitation}", json=edit).status_code == 200
    with system_session() as s:
        assert s.scalars(select(Invitation.starts_at)).one() == at.replace(hour=18, tzinfo=ZoneInfo(INDIA))
        assert s.scalar(select(ProposalVersion.expires_at).where(ProposalVersion.public_token == token)) == ends
    assert page(token).json()["sheet"]["timezone"] == INDIA and proposal(shop, draft)["sheet"]["timezone"] == LONDON
    assert zone_of_new(shop) == LONDON


def zone_of_new(shop):
    return Client().get(f"/api/public/invitations/{create(shop)[1]}").json()["timezone"]


def test_working_hours_follow_the_zone(smtp):
    shop = make_shop(smtp.port)
    hours = [[["10:00", "12:00"]]] * 7
    shop.http.put("/api/calendar", json={"enabled": True, "smtp_account_id": str(shop.account), "hours": hours})
    for zone in (INDIA, NEW_YORK):
        shop.zone(zone)
        days = Client().get(f"/api/public/booking/{shop.link}/times?service_id={shop.service}").json()["days"]
        for day, times in days.items():
            assert all(datetime.fromisoformat(t).astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d") == day for t in times)
        full = list(days.values())[-1]
        assert [datetime.fromisoformat(t).astimezone(ZoneInfo(zone)).strftime("%H:%M") for t in full] == ["10:00", "10:30", "11:00"]
        assert visit(shop, datetime.fromisoformat(full[0]), email=f"{uuid4().hex[:6]}@example.org").status_code == 200


# --- Nights when the clocks change ---------------------------------------------------------

def test_a_skipped_time_is_refused_and_lengths_stay_right(smtp):
    shop = make_shop(smtp.port)
    shop.zone(NEW_YORK)
    with pytest.raises(Problem, match="does not exist"):
        moment_of(date(2028, 3, 12), time(2, 30), NEW_YORK)
    r = form(shop, datetime(2028, 3, 12, 2, 30))
    assert r.status_code == 400 and "does not exist" in r.json()["message"]
    r = shop.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": {"title": "T", "place": "P", "starts_at": "2028-03-12T02:30"}})
    assert r.status_code == 400 and "does not exist" in r.json()["message"]
    # 2 hours that start at 00:30 on the night when the clocks go back, from a CSV file and from the form.
    service = shop.http.post("/api/services", json={"name": "Night shift", "minutes": 120}).json()["id"]
    data = {"content": "Client,Email,Service,Date,Time\nA,a@example.org,Night shift,05/11/2028,00:30\nB,b@example.org,Night shift,12/03/2028,02:30\n",
            "mapping": {"client_name": "Client", "client_email": "Email", "service": "Service", "date": "Date", "time": "Time"}}
    rows = shop.http.post("/api/appointments/csv/preview", json=data).json()["rows"]
    assert rows[0]["errors"] == [] and "does not exist" in rows[1]["errors"][0]
    r = shop.http.post("/api/appointments/csv/create", json=data | {"key": uuid4().hex, "smtp_account_id": str(shop.account)})
    assert r.status_code == 200, r.text
    assert form(shop, datetime(2028, 3, 12, 1, 0), service_id=service).status_code == 200
    with system_session() as s:
        booked = s.scalars(select(Appointment).order_by(Appointment.starts_at)).all()
        assert [a.ends_at - a.starts_at for a in booked] == [timedelta(hours=2)] * 2
        assert booked[1].starts_at == datetime(2028, 11, 5, 4, 30, tzinfo=UTC)


@pytest.mark.parametrize("day,hours", [(date(2028, 3, 12), 23), (date(2028, 11, 5), 25), (date(2028, 11, 6), 24)])
def test_free_times_on_a_day_when_clocks_change(smtp, monkeypatch, day, hours):
    shop = make_shop(smtp.port)
    shop.zone(NEW_YORK)
    freeze(monkeypatch, datetime.combine(day - timedelta(days=2), time(12), UTC))
    with system_session() as s:
        c = s.get_one(Calendar, shop.id)
        r = scheduling.rules(c, s.get_one(Service, shop.service))
        free = scheduling.free_times(s, c, r, day, 1)[day.isoformat()]
        real = [t.astimezone(UTC) for t in free]
        # Open from 00:00 to 23:30, one hour each, every 30 minutes.
        assert len(set(real)) == len(real) == hours * 2 - 2
        assert {b - a for a, b in zip(real, real[1:])} == {timedelta(minutes=30)}
        assert {t.astimezone(ZoneInfo(NEW_YORK)).date() for t in real} == {day}
        # Everything that is offered can be booked, also the hour that comes twice.
        assert all(scheduling.is_free(s, c, r, t) for t in real)


def test_reminder_is_24_real_hours_before_a_clock_change(smtp):
    shop = make_shop(smtp.port)
    shop.zone(NEW_YORK)
    form(shop, datetime(2028, 11, 5, 10, 0))
    reminder = next(x for x in shop.sends() if x.kind == "reminder")
    assert reminder.not_before == datetime(2028, 11, 4, 15, tzinfo=UTC)


# --- Today ---------------------------------------------------------------------------------

def test_today_on_invoices_is_the_day_of_the_business(tenant, monkeypatch):
    """8 pm on 1 March in New York is already 2 March in India."""
    tenant.zone(NEW_YORK)
    freeze(monkeypatch, datetime(2028, 3, 2, 1, tzinfo=UTC))
    tenant.http.post(f"/api/invoices/{tenant.invoice()}/paid", json={"paid": True})
    data = {"key": uuid4().hex, "content": "Client,Email,Work,Price\nA,a@example.org,Logo,10\n",
            "mapping": {"client_name": "Client", "client_email": "Email", "description": "Work", "unit_price": "Price"}}
    assert tenant.http.post("/api/csv/create", json=data).status_code == 200
    with system_session() as s:
        assert s.scalar(select(Invoice.paid_on).where(Invoice.payment_status == "paid")) == date(2028, 3, 1)
        assert s.scalar(select(Invoice.issue_date).where(Invoice.client_email == "a@example.org")) == date(2028, 3, 1)


# --- The database update -------------------------------------------------------------------

OLD_BUSINESS = """INSERT INTO businesses (id, name, contact_name, email, phone, address, upi_id, payment_link, invoice_prefix, next_invoice_number,
    gstin, state_code, currency, default_tax, tax_name, tax_number, tax_invoice_prefix, email_shows_tax, status)
    VALUES (:id, :n, '', 'a@example.com', '', '', '', '', 'INV-', 1, '', '', 'INR', 'tax', 'Tax', '', 'GST/', false, 'active')"""
OLD_INVITATION = """INSERT INTO invitations (id, business_id, title, starts_at, place, message, rsvp_open, public_token)
    VALUES (:id, :id, :n, '2027-05-01 18:30+05:30', 'Pune', '', true, :n)"""


def test_update_keeps_the_data_of_existing_businesses(monkeypatch):
    url = make_url(OWNER)
    name = f"{url.database}_old"
    with create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    old = url.set(database=name)
    monkeypatch.setattr(settings(), "migration_database_url", old.render_as_string(hide_password=False))
    command.upgrade(Config("alembic.ini"), "0006")
    engine = create_engine(old)
    with engine.begin() as c:
        for n, zone in enumerate((None, INDIA, NEW_YORK), start=1):
            id = f"00000000-0000-0000-0000-00000000000{n}"
            c.execute(text(OLD_BUSINESS), {"id": id, "n": str(n)})
            c.execute(text(OLD_INVITATION), {"id": id, "n": str(n)})
            if zone:
                c.execute(text("INSERT INTO calendars (business_id, public_token, enabled, timezone, hours) VALUES (:id, :n, true, :z, '[]')"),
                          {"id": id, "n": str(n), "z": zone})
    see = lambda q: list(map(tuple, c.execute(text(q)).all()))
    for _ in range(2):  # and back, and forward again
        command.upgrade(Config("alembic.ini"), "head")
        with engine.begin() as c:
            assert see("SELECT name, timezone FROM businesses ORDER BY name") == [("1", INDIA), ("2", INDIA), ("3", NEW_YORK)]
            assert see("SELECT title, timezone, starts_at FROM invitations ORDER BY title") == [
                (str(n), INDIA, datetime(2027, 5, 1, 13, tzinfo=UTC)) for n in (1, 2, 3)]
            assert see("SELECT enabled FROM calendars") == [(True,), (True,)]
        command.downgrade(Config("alembic.ini"), "0006")
        with engine.begin() as c:
            assert see("SELECT timezone FROM calendars ORDER BY public_token") == [(INDIA,), (NEW_YORK,)]
    engine.dispose()
