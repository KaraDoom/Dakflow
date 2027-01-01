"""What the super admin can set up, see and do, and that nobody else can."""
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app import captcha, services, tasks
from app.config import settings
from app.db import system_session
from app.models import Activity, LoginSession, ServiceSettings
from conftest import Client, Tenant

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
    assert now["open"] and Client().get(f"/api/public/booking/{now['url'].split('/b/')[1]}").json()["captcha_key"] == KEYS["turnstile_site_key"]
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
    token = tenant.http.get("/api/calendar").json()["url"].split("/b/")[1]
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
