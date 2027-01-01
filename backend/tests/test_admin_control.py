"""What the super admin can set up, see and do, and that nobody else can."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app import captcha, ledger, sender, services, tasks
from app.config import settings
from app.db import system_session, tenant_session
from app.models import TENANT_TABLES, Activity, LoginSession, ServiceSettings, Subscription
from app.timeutil import now
from conftest import PASSWORD, Client, Tenant
from test_isolation import private_tries

KEYS = {"turnstile_site_key": "0x4AAAAAAA-site", "turnstile_secret_key": "0x4AAAAAAA-secret"}


@pytest.fixture
def cloudflare(monkeypatch):
    asked = []

    def ask(secret, token, ip):
        asked.append(secret)
        return {"success": False, "error-codes": ["invalid-input-response" if secret == KEYS["turnstile_secret_key"] else "invalid-input-secret"]}
    monkeypatch.setattr(captcha, "ask", ask)
    return asked


def mail_server(smtp, **more):
    return {"system_smtp_host": "127.0.0.1", "system_smtp_port": smtp.port, "system_smtp_security": "none",
            "system_smtp_username": "me", "system_smtp_password": "own-mail-secret", "system_from_email": "hello@example.com",
            "admin_notify_email": "boss@example.com", **more}


def opened(admin, t) -> Client:
    """The admin's browser after opening the customer's account."""
    assert admin.post(f"/api/admin/customers/{t.id}/open").status_code == 200
    return admin


def log():
    with system_session() as s:
        return [(a.actor, a.action, a.detail) for a in s.scalars(select(Activity).order_by(Activity.id))]


def booking(t, enabled=True):
    return t.http.put("/api/calendar", json={"enabled": enabled, "smtp_account_id": str(t.account), "hours": [[["10:00", "18:00"]]] * 7})


def test_booking_opens_once_the_admin_saves_the_keys(admin, tenant, cloudflare, monkeypatch):
    monkeypatch.setattr(settings(), "environment", "production")
    tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30})
    assert booking(tenant).status_code == 409
    page = lambda: admin.get(f"/api/admin/customers/{tenant.id}").json()["booking"]
    assert page()["missing"] == ["keys", "customer"] and admin.get("/api/admin/dashboard").json()["booking_ready"] is False
    wrong = admin.put("/api/admin/services/booking", json={**KEYS, "turnstile_secret_key": "wrong"})
    assert wrong.status_code == 400 and wrong.json()["field"] == "turnstile_secret_key"
    assert booking(tenant).status_code == 409  # a wrong key is not saved
    assert admin.put("/api/admin/services/booking", json=KEYS).status_code == 200
    assert booking(tenant).status_code == 200
    now = page()
    assert now["open"] and Client().get(f"/api/public/booking/{now['url'].split('/book/')[1]}").json()["captcha_key"] == KEYS["turnstile_site_key"]
    # Without a new secret the saved one stays. For another site key it must be typed again.
    assert admin.put("/api/admin/services/booking", json={**KEYS, "turnstile_secret_key": ""}).status_code == 200
    assert cloudflare[-1] == KEYS["turnstile_secret_key"]
    assert admin.put("/api/admin/services/booking", json={"turnstile_site_key": "another-site"}).json()["field"] == "turnstile_secret_key"
    admin.delete("/api/admin/services/booking")
    assert page()["missing"] == ["keys"]


def test_own_email_is_tried_before_it_is_saved(admin, smtp, monkeypatch):
    smtp.refuse_login = True
    r = admin.put("/api/admin/services/email", json=mail_server(smtp))
    assert r.status_code == 400 and "password" in r.json()["message"]
    assert not admin.get("/api/admin/services").json()["groups"]["email"]["from_panel"]
    smtp.refuse_login = False
    r = admin.put("/api/admin/services/email", json=mail_server(smtp))
    assert r.status_code == 200 and smtp.messages[-1][0] == "boss@example.com"
    everything = r.text + admin.get("/api/admin/services").text + admin.get("/api/admin/activity").text
    assert r.json()["groups"]["email"]["has_secret"] and "own-mail-secret" not in everything
    with system_session() as s:
        assert "own-mail-secret" not in s.get_one(ServiceSettings, 1).values_enc
    # The saved password is never sent to another server.
    moved = admin.put("/api/admin/services/email", json=mail_server(smtp, system_smtp_host="localhost", system_smtp_password=""))
    assert moved.json()["field"] == "system_smtp_password"
    # New applications now go to the address in the panel.
    assert services.live().admin_notify_email == "boss@example.com"


def test_admin_writes_an_email_and_sees_why_it_failed(admin, tenant, smtp):
    letter = {"to": tenant.email, "subject": "Your set-up", "message": "Hello\nIt is ready."}
    admin.put("/api/admin/services/email", json=mail_server(smtp))
    assert admin.post("/api/admin/email", json=letter).status_code == 200
    to, body = smtp.messages[-1]
    assert to == tenant.email and b"hello@example.com" in body and b"It is ready." in body
    assert tenant.usage()["used"] == 0  # not counted as the customer's email
    assert ("admin", "Email sent", f"{tenant.email}: Your set-up") in log()
    smtp.rcpt_reply[tenant.email] = b"550 5.1.1 No such user"
    r = admin.post("/api/admin/email", json=letter)
    assert r.status_code == 502 and "No such user" in r.json()["message"]
    assert admin.get("/api/admin/dashboard").json()["mail_problem"] == ""  # one wrong address is not a broken set-up
    smtp.refuse_login = True
    with pytest.raises(OSError):
        tasks.system_email.run(tenant.email, "Password link", "x")
    assert "Bad credentials" in admin.get("/api/admin/dashboard").json()["mail_problem"]
    smtp.refuse_login = False
    smtp.rcpt_reply.clear()
    assert admin.post("/api/admin/email", json=letter).status_code == 200
    assert admin.get("/api/admin/dashboard").json()["mail_problem"] == ""
    assert admin.post("/api/admin/email", json={**letter, "subject": "a\r\nBcc: x@example.org"}).status_code == 200
    assert b"\nBcc:" not in smtp.messages[-1][1]


def test_admin_sees_the_email_accounts_but_no_password(admin, tenant):
    r = admin.get(f"/api/admin/customers/{tenant.id}")
    a = r.json()["accounts"][0]
    assert (a["host"], a["username"], a["security"], a["status"]) == ("127.0.0.1", "u", "none", "ok") and a["port"]
    assert "password" not in r.text.replace("password-link", "") and "smtp-secret-pw" not in r.text


def test_a_feature_that_is_off_is_refused_and_keeps_the_records(admin, tenant, smtp):
    inv = tenant.invoice()
    tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30})
    booking(tenant)
    token = tenant.http.get("/api/calendar").json()["url"].split("/book/")[1]
    assert Client().get(f"/api/public/booking/{token}").json()["open"]
    turn = lambda **f: admin.put(f"/api/admin/customers/{tenant.id}", json={"features": f})
    assert turn(invoices=False, appointments=False).status_code == 200
    assert tenant.http.get("/api/me").json()["features_off"] == ["invoices", "appointments"]
    for method, url in (("POST", "/api/invoices"), ("POST", "/api/invoices/send"), ("DELETE", f"/api/invoices/{inv}"), ("POST", "/api/csv/create"),
                        ("PUT", "/api/calendar"), ("POST", "/api/services"), ("POST", "/api/blocked-dates"), ("POST", "/api/appointments")):
        assert tenant.http.request(method, url, json={}).status_code == 403, url
    assert tenant.http.get(f"/api/invoices/{inv}").status_code == 200
    assert not Client().get(f"/api/public/booking/{token}").json()["open"]
    assert tenant.http.post("/api/invitations", json={}).status_code == 422  # still on
    other = Tenant("Bilal Traders", port=smtp.port)
    other.invoice()  # only this business is affected
    turn(invoices=True)
    assert tenant.send(inv).status_code == 200
    assert tenant.http.get("/api/me").json()["features_off"] == ["appointments"]
    assert ("admin", "Feature turned off", "invoices") in log()
    assert turn(everything=False).status_code == 422


def test_admin_works_in_a_customers_account(admin, tenant, smtp):
    other = Tenant("Bilal Traders", port=smtp.port)
    theirs = other.invoice()
    http = opened(admin, tenant)
    assert http.get("/api/me").json()["opened_by_admin"] == str(tenant.id)
    assert tenant.http.get("/api/me").json()["opened_by_admin"] is None
    account = http.get("/api/smtp").json()[0]
    assert http.post(f"/api/smtp/{account['id']}/test").json()["status"] == "ok"
    body = {k: account[k] for k in ("from_name", "from_email", "host", "port", "security", "username", "daily_limit")} | {"label": "By admin"}
    assert http.put(f"/api/smtp/{account['id']}", json=body).status_code == 200
    assert ("admin", "Email account changed", account["from_email"]) in log()
    assert http.get(f"/api/invoices/{theirs}").status_code == 404  # one account at a time
    inv = tenant.invoice()
    http.post(f"/api/smtp/{account['id']}/test")
    sent = http.post("/api/invoices/send", json={"key": uuid4().hex, "smtp_account_id": account["id"], "invoice_ids": [inv]})
    assert sent.status_code == 200
    assert admin.get("/api/admin/dashboard").status_code == 200  # still signed in as the admin
    # Leaving ends only the customer's side.
    assert http.post("/api/auth/logout").status_code == 200
    assert http.get("/api/me").status_code == 401 and admin.get("/api/admin/dashboard").status_code == 200


def test_signing_out_as_admin_closes_opened_accounts(admin, tenant):
    http = opened(admin, tenant)
    admin.post("/api/auth/logout?admin=true")
    assert http.get("/api/me").status_code == 401
    assert tenant.http.get("/api/me").status_code == 200  # the customer stays signed in


def test_an_opened_account_is_not_an_admin_session(admin, tenant):
    token = opened(admin, tenant).cookies["df_session"]
    visitor = Client()
    visitor.cookies.set("df_admin", token)
    assert visitor.get("/api/admin/auth/me").status_code == 401
    assert visitor.get("/api/admin/customers").status_code == 401
    with system_session() as s:
        assert sum(x.user_id is not None and x.admin_id is not None for x in s.scalars(select(LoginSession))) == 1


@pytest.mark.parametrize("method, path, body", [
    ("GET", "services", None), ("PUT", "services/booking", KEYS), ("DELETE", "services/email", None),
    ("POST", "email", {"to": "a@example.org", "subject": "x", "message": "x"}), ("POST", "customers/{id}/open", None),
    ("PUT", "customers/{id}", {"features": {"invoices": True}})])
def test_only_the_admin_has_these_powers(tenant, method, path, body):
    url = "/api/admin/" + path.replace("{id}", str(tenant.id))
    for who in (Client(), tenant.http):
        assert who.request(method, url, json=body).status_code == 401


def test_a_business_cannot_read_the_set_up(admin, tenant, smtp):
    from app.db import tenant_session
    admin.put("/api/admin/services/email", json=mail_server(smtp))
    with tenant_session(tenant.id) as s:
        assert s.execute(text("SELECT count(*) FROM service_settings")).scalar() == 0


def test_hours_are_saved_without_online_booking(tenant, monkeypatch):
    monkeypatch.setattr(settings(), "environment", "production")  # and no Cloudflare keys
    tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30})
    hours = [[["08:00", "12:00"]]] + [[]] * 6
    assert tenant.http.put("/api/calendar", json={"hours": hours}).status_code == 200
    refused = tenant.http.put("/api/calendar", json={"enabled": True, "smtp_account_id": str(tenant.account)})
    assert refused.status_code == 409
    d = tenant.http.get("/api/calendar").json()
    assert d["hours"] == hours and not d["enabled"]
    monkeypatch.setattr(settings(), "environment", "test")
    assert tenant.http.put("/api/calendar", json={"enabled": True, "smtp_account_id": str(tenant.account)}).status_code == 200
    assert tenant.http.get("/api/calendar").json()["hours"] == hours
    assert tenant.http.put("/api/calendar", json={"hours": [[]] * 7}).status_code == 400  # clients could book nothing


# --- Undo a payment -----------------------------------------------------------------------

def pay(admin, t, **more):
    r = admin.post(f"/api/admin/customers/{t.id}/payments", json={
        "key": uuid4().hex, "kind": "plan", "plan_code": "growth", "interval": "monthly", "start": "now", "amount": "12.00",
        "paid_on": now().date().isoformat(), "method": "UPI", "reference": "x", **more})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def undo(admin, id):
    return admin.post(f"/api/admin/payments/{id}/undo")


def test_undoing_an_upgrade_brings_the_old_plan_back(admin, tenant, smtp):
    tenant.send(tenant.invoice())
    sender.run_account(tenant.account)
    before = tenant.usage()
    wrong = pay(admin, tenant)
    assert tenant.usage()["plan_name"] != before["plan_name"]
    tenant.send(tenant.invoice())  # one email from the wrong plan is waiting
    assert undo(admin, wrong).status_code == 200
    after = tenant.usage()
    assert {k: after[k] for k in ("plan_name", "plan_left", "plan_ends_at")} == {k: before[k] for k in ("plan_name", "plan_left", "plan_ends_at")}
    sender.run_account(tenant.account)  # the waiting one still goes out
    assert len(smtp.messages) == 2 and tenant.usage()["plan_left"] == before["plan_left"] and tenant.usage()["held"] == 0
    assert undo(admin, wrong).status_code == 409
    rows = admin.get(f"/api/admin/customers/{tenant.id}").json()["payments"]
    assert [bool(r["undone_at"]) for r in rows] == [True, False]


def test_undoing_other_payments(admin, tenant):
    left = tenant.usage()["left"]
    extra = pay(admin, tenant, kind="extra", plan_code="", interval="", packs=2)
    assert tenant.usage()["extra_left"] > 0
    undo(admin, extra)
    assert tenant.usage()["left"] == left and tenant.usage()["extra_left"] == 0
    # Two plans are booked for later. Without the first, the second moves up.
    first, _ = pay(admin, tenant, start="after"), pay(admin, tenant, start="after", plan_code="starter")
    ends = tenant.usage()["plan_ends_at"]
    undo(admin, first)
    upcoming = admin.get(f"/api/admin/customers/{tenant.id}").json()["upcoming"]
    assert [x["starts_at"][:19] for x in upcoming] == [ends[:19]]
    # Without the running plan, the next one starts now.
    running = admin.get(f"/api/admin/customers/{tenant.id}").json()["payments"][-1]["id"]
    undo(admin, running)
    page = admin.get(f"/api/admin/customers/{tenant.id}").json()
    assert page["upcoming"] == [] and page["usage"]["plan_name"] and page["usage"]["plan_left"] == page["usage"]["plan_granted"]
    undo(admin, next(p["id"] for p in page["payments"] if not p["undone_at"]))
    assert tenant.usage()["plan_name"] is None and tenant.send(tenant.invoice()).status_code == 409


def test_a_payment_can_only_be_marked_as_undone(admin, tenant):
    id = admin.get(f"/api/admin/customers/{tenant.id}").json()["payments"][0]["id"]
    for session, sql in ((system_session, "UPDATE payments SET amount = 1"), (system_session, "DELETE FROM payments"),
                         (lambda: tenant_session(tenant.id), "UPDATE payments SET undone_at = now()")):
        with session() as s, pytest.raises(DBAPIError):
            s.execute(text(sql))
    assert tenant.http.post(f"/api/admin/payments/{id}/undo").status_code == 401


# --- Sign-in email ------------------------------------------------------------------------

def test_admin_changes_the_sign_in_email(admin, tenant, smtp, outbox):
    url, other = f"/api/admin/customers/{tenant.id}/contact", Tenant(port=smtp.port)
    assert admin.put(url, json={"login_email": other.email}).json()["field"] == "login_email"
    tenant.http.post("/api/auth/forgot", json={"email": tenant.email})
    assert admin.put(url, json={"login_email": "New@Example.org", "contact_name": "Asha"}).status_code == 200
    assert tenant.http.get("/api/me").status_code == 401 and other.http.get("/api/me").status_code == 200
    sign_in = lambda email: Client().post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code
    assert sign_in("new@example.org") == 200 and sign_in(tenant.email) != 200
    page = admin.get(f"/api/admin/customers/{tenant.id}").json()
    assert (page["login_email"], page["contact_name"]) == ("new@example.org", "Asha")
    assert other.http.put(url, json={"login_email": "x@example.org"}).status_code == 401


# --- Delete a customer --------------------------------------------------------------------

def rows_of(t):
    with system_session() as s:
        return {table: n for table, column in TENANT_TABLES.items()
                if (n := s.scalar(text(f"SELECT count(*) FROM {table} WHERE {column} = :id"), {"id": t.id}))}


def fill(t):
    """Something in every table."""
    for method, path, body in private_tries(t):
        if path.endswith(("/cancel", "/image")) or "/guests/" in path:
            continue
        t.http.request(method, path, json=body)
    t.http.post("/api/blocked-dates", json={"first": (now() + timedelta(days=30)).date().isoformat()})
    t.http.put("/api/calendar", json={"enabled": True, "smtp_account_id": str(t.account)})
    t.send(t.invoice())
    sender.run_account(t.account)
    with system_session() as s:
        sender.suppress(s, t.id, "gone@example.org", "opt_out")
        s.commit()


def test_deleting_a_customer_leaves_only_the_payments(admin, smtp):
    gone, stays = Tenant("Asha Studio", port=smtp.port), Tenant("Bilal Traders", port=smtp.port)
    fill(gone), fill(stays)
    before, url = rows_of(stays), f"/api/admin/customers/{gone.id}"
    assert {"ledger", "sends", "invoices", "invoice_files", "appointments", "invitations", "mailings", "rsvps", "suppressions"} <= rows_of(gone).keys()
    assert admin.post(f"{url}/delete", json={"name": "Bilal Traders"}).json()["field"] == "name" and rows_of(gone)["invoices"]
    assert stays.http.post(f"{url}/delete", json={"name": "Asha Studio"}).status_code == 401
    assert admin.post(f"{url}/delete", json={"name": " asha studio "}).status_code == 200
    assert rows_of(gone) == {"businesses": 1, "payments": 1} and rows_of(stays) == before
    with system_session() as s:
        row = s.execute(text("SELECT status, name, email, contact_name, address, phone, upi_id FROM businesses WHERE id = :i"), {"i": gone.id}).one()
        assert tuple(row) == ("deleted", "Asha Studio", "", "", "", "", "")
        assert s.scalar(text("SELECT count(*) FROM activity WHERE business_id = :i"), {"i": gone.id}) == 1
    assert gone.http.get("/api/me").status_code == 401 and stays.http.get("/api/me").status_code == 200
    assert [c["name"] for c in admin.get("/api/admin/customers").json()["rows"]] == ["Bilal Traders"]
    for r in (admin.get(url), admin.put(url, json={"status": "active"}), admin.post(f"{url}/open"), admin.post(f"{url}/delete", json={"name": "Asha Studio"})):
        assert r.status_code == 404
    paid = admin.get("/api/admin/payments").json()["rows"]
    assert sorted((p["business"], p["deleted"]) for p in paid) == [("Asha Studio", True), ("Bilal Traders", False)]
    assert undo(admin, next(p["id"] for p in paid if p["deleted"])).status_code == 404
    assert sender.run_account(gone.account) is None  # a worker that still had the address
    assert admin.get("/api/admin/dashboard").status_code == 200 and admin.get("/api/admin/activity").status_code == 200


def test_only_the_admin_scope_can_erase(tenant, smtp):
    other = Tenant(port=smtp.port)
    for who in (other.id, tenant.id):
        with tenant_session(tenant.id) as s, pytest.raises(DBAPIError):
            s.execute(text("SELECT erase_business(:i)"), {"i": who})
    with system_session() as s, pytest.raises(DBAPIError):
        s.execute(text("SELECT set_config('app.erasing', :i, true)"), {"i": str(tenant.id)})
        s.execute(text("DELETE FROM ledger"))
