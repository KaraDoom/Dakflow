"""One business must never reach another's data, through the API or through the database."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db import new_session, system_session, tenant_session
from app.models import SYSTEM_TABLES, TENANT_TABLES, Base, Business, Invoice
from app.sender import run_account
from app.timeutil import now
from conftest import Client, Tenant


@pytest.fixture
def pair(smtp):
    a, b = Tenant("Asha Studio", port=smtp.port), Tenant("Bilal Traders", port=smtp.port)
    a.inv = a.invoice()
    a.send(a.inv)
    run_account(a.account)
    a.draft = a.invoice()
    return a, b


def private_tries(a):
    """Appointment and invitation routes, in an order in which all of them work for the owner."""
    start = (now() + timedelta(days=9)).replace(microsecond=0)
    service = a.http.post("/api/services", json={"name": "Haircut", "minutes": 30}).json()["id"]
    appt = a.http.post("/api/appointments", json={
        "key": uuid4().hex, "service_id": service, "start": start.isoformat(), "smtp_account_id": str(a.account),
        "client_name": "Ravi", "client_email": "c@example.org"}).json()["id"]
    event = {"title": "Opening", "starts_at": start.isoformat(), "place": "Pune", "capacity": 1, "waiting_list": True}
    inv = a.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": event}).json()["id"]
    token = a.http.get(f"/api/invitations/{inv}").json()["url"].split("/v/")[1]
    Client().post(f"/api/public/invitations/{token}/rsvp", json={"name": "Meera", "contact": "9876543210", "answer": "yes"})
    Client().post(f"/api/public/invitations/{token}/rsvp", json={"name": "Nila", "contact": "9876543211", "answer": "yes"})
    guest, second = (a.http.get(f"/api/invitations/{inv}/guests?answer={x}").json()["rows"][0]["id"] for x in ("yes", "waiting"))
    reminder = next(x.id for x in a.sends() if x.kind == "reminder")
    letter = a.http.post("/api/mailings", json={"key": uuid4().hex, "smtp_account_id": str(a.account), "subject": "Closed on Monday",
                                                "message": "See you on Tuesday.", "emails": "y@example.org"}).json()["id"]
    return [
        ("GET", f"/api/mailings/{letter}", None),
        ("POST", f"/api/mailings/{letter}/send", {"key": uuid4().hex, "smtp_account_id": str(a.account), "emails": "z@example.org"}),
        ("PUT", f"/api/services/{service}", {"name": "Haircut", "minutes": 30}),
        ("GET", f"/api/appointments/{appt}", None),
        ("POST", f"/api/emails/{reminder}/cancel", None),
        ("POST", f"/api/appointments/{appt}/move", {"start": (start + timedelta(days=1)).isoformat()}),
        ("POST", f"/api/appointments/{appt}/way", {"kind": "in_person", "address": "Pune"}),
        ("POST", f"/api/appointments/{appt}/guests", {"guests": [{"email": "g@example.org"}]}),
        ("POST", f"/api/appointments/{appt}/cancel", None),
        ("GET", f"/api/invitations/{inv}", None), ("PUT", f"/api/invitations/{inv}", event),
        ("GET", f"/api/invitations/{inv}/guests", None), ("GET", f"/api/invitations/{inv}/guests.csv", None),
        ("POST", f"/api/invitations/{inv}/guests/{second}/place", None),
        ("DELETE", f"/api/invitations/{inv}/guests/{guest}", None), ("POST", f"/api/invitations/{inv}/rsvp", {"open": True}),
        ("DELETE", f"/api/invitations/{inv}/image", None),
        ("POST", f"/api/invitations/{inv}/send", {"key": uuid4().hex, "smtp_account_id": str(a.account), "emails": "z@example.org"}),
        ("POST", f"/api/invitations/{inv}/news", {"key": uuid4().hex, "smtp_account_id": str(a.account)}),
        ("POST", f"/api/invitations/{inv}/cancel", {"key": uuid4().hex, "smtp_account_id": str(a.account)}),
    ]


def test_api_hides_other_businesses(pair):
    a, b = pair
    send, batch = a.sends()[0].id, a.sends()[0].batch_id
    body = {"client_name": "X", "client_email": "x@example.org", "issue_date": "2026-12-24",
            "items": [{"description": "x", "quantity": "1", "unit_price": "1"}]}
    account = {"label": "x", "from_name": "x", "from_email": "x@example.org", "host": "h.example.org", "port": 587,
               "security": "starttls", "username": "x", "password": "x", "daily_limit": 5}
    tries = [
        ("GET", f"/api/invoices/{a.inv}", None), ("GET", f"/api/invoices/{a.inv}/pdf", None),
        ("PUT", f"/api/invoices/{a.draft}", body), ("DELETE", f"/api/invoices/{a.draft}", None),
        ("POST", f"/api/invoices/{a.inv}/paid", {"paid": True}),
        ("PUT", f"/api/smtp/{a.account}", account), ("DELETE", f"/api/smtp/{a.account}", None),
        ("POST", f"/api/smtp/{a.account}/test", None), ("POST", f"/api/batches/{batch}/cancel", None),
        ("POST", f"/api/emails/{send}/resolve", {"was_sent": True}),
    ]
    for method, url, json in tries:
        assert b.http.request(method, url, json=json).status_code == 404, (method, url)
    for method, url, json in private_tries(a):
        r = b.http.request(method, url, json=json)
        assert r.status_code == 404, (method, url, r.text)
        assert a.http.request(method, url, json=json).status_code == 200, (method, url)  # the owner can
    # Another business's invoice or email account cannot be used in a send either.
    assert b.send(a.draft).status_code == 404
    mine = b.invoice()
    r = b.http.post("/api/invoices/send", json={"key": uuid4().hex, "smtp_account_id": str(a.account), "invoice_ids": [mine]})
    assert r.status_code == 404
    assert b.http.get("/api/smtp").json()[0]["id"] == str(b.account)
    assert [r["id"] for r in b.http.get("/api/invoices").json()["rows"]] == [mine]
    assert b.http.get("/api/emails").json()["rows"] == []
    assert b.http.get("/api/appointments").json()["rows"] == [] and b.http.get("/api/invitations").json()["rows"] == [] and b.http.get("/api/mailings").json()["rows"] == []
    assert b.usage()["used"] == 0 and a.usage()["used"] == 1


def test_database_hides_rows_even_without_a_filter(pair):
    a, b = pair
    with tenant_session(b.id) as s:
        for table, column in TENANT_TABLES.items():
            owners = {r[0] for r in s.execute(text(f"SELECT {column} FROM {table}"))}
            assert owners <= {b.id}, table
        for table in SYSTEM_TABLES:
            assert s.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
        assert s.execute(text("UPDATE invoices SET notes = 'x' WHERE business_id = :a"), {"a": a.id}).rowcount == 0
        assert s.execute(text("DELETE FROM invoices WHERE business_id = :a"), {"a": a.id}).rowcount == 0


def test_database_refuses_rows_written_for_another_business(pair):
    a, b = pair
    with tenant_session(b.id) as s, pytest.raises(DBAPIError, match="row-level security"):
        s.execute(text("INSERT INTO suppressions (id, business_id, email, reason) VALUES (gen_random_uuid(), :a, 'x', 'opt_out')"), {"a": a.id})


def test_session_without_a_scope_sees_nothing(pair):
    with new_session("") as s:
        assert s.scalars(select(Business)).all() == []
        assert s.scalars(select(Invoice)).all() == []


def test_every_table_has_a_row_rule(database):
    with database.connect() as c:
        ruled = set(c.execute(text("SELECT relname FROM pg_class WHERE relrowsecurity")).scalars())
    assert ruled == set(Base.metadata.tables) - {"controls"}
    assert ruled == set(TENANT_TABLES) | set(SYSTEM_TABLES)


def test_app_role_cannot_bypass_rules():
    with system_session() as s:
        assert s.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")).scalar() is False


def test_signed_out_and_wrong_role_are_refused(tenant, admin):
    nobody = Client()
    for url in ("/api/dashboard", "/api/invoices", "/api/smtp", "/api/usage", "/api/settings", "/api/emails",
                "/api/appointments", "/api/calendar", "/api/invitations"):
        assert nobody.get(url).status_code == 401
        assert admin.get(url).status_code == 401
    for url in ("dashboard", "applications", "customers", "payments", "sending-health", "abuse", "activity"):
        assert nobody.get(f"/api/admin/{url}").status_code == 401
        assert tenant.http.get(f"/api/admin/{url}").status_code == 401
    assert tenant.http.post("/api/admin/stop-all", json={"on": True}).status_code == 401
