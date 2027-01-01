import json
import re
import smtplib
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from email import message_from_bytes, policy
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app import cli, net, sender
from app.config import Settings, settings
from app.db import system_session
from app.errors import Problem
from app.invoicing import create, guess_mapping, preview, read_csv
from app.ledger import lock_business
from app.models import AuthToken, SmtpAccount, User
from app.render import money
from conftest import PASSWORD, Client, Tenant

APPLY = {"business_name": "Meera Foods", "contact_name": "Meera", "email": "meera@example.com", "phone": "9999999999",
         "about": "Tiffin service", "gst_registered": False, "plan_code": "starter"}
PAY = {"kind": "plan", "plan_code": "starter", "interval": "monthly", "amount": "249", "paid_on": "2026-12-01",
       "method": "UPI", "reference": "UTR1"}


def link_token(mail):
    return re.search(r"/set-password\S*#(\S+)", mail[2])[1]


def test_from_application_to_paid_invoice(smtp, admin, outbox):
    visitor = Client()
    assert visitor.post("/api/public/applications", json=APPLY).status_code == 200
    assert outbox[-1][0] == "admin@example.com" and "Meera Foods" in outbox[-1][1]
    app_row = admin.get("/api/admin/applications").json()["rows"][0]
    body = {"application_id": app_row["id"], "name": "Meera Foods", "email": "meera@example.com", "payment": PAY}
    r = admin.post("/api/admin/customers", json=body)
    assert r.status_code == 200 and "password" not in r.text
    assert admin.post("/api/admin/customers", json=body).status_code == 409
    assert outbox[-1][0] == "meera@example.com"
    token = link_token(outbox[-1])

    me = Client()
    assert me.post("/api/auth/set-password", json={"token": token, "password": "short"}).status_code == 422
    assert me.post("/api/auth/set-password", json={"token": token, "password": PASSWORD}).status_code == 200
    assert me.post("/api/auth/set-password", json={"token": token, "password": PASSWORD}).status_code == 410
    assert me.post("/api/auth/login", json={"email": "Meera@Example.com", "password": PASSWORD}).status_code == 200
    account = {"label": "Main", "from_name": "Meera Foods", "from_email": "billing@example.com", "host": "127.0.0.1",
               "port": smtp.port, "security": "none", "username": "u", "password": "smtp-secret-pw", "daily_limit": 100}
    account_id = me.post("/api/smtp", json=account).json()["id"]
    inv = me.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
        "client_name": "Ravi", "client_email": "ravi@example.org", "issue_date": "2026-12-24",
        "items": [{"description": "Lunch", "quantity": "3", "unit_price": "120.50"}]}}).json()["id"]
    send = {"key": uuid4().hex, "smtp_account_id": account_id, "invoice_ids": [inv]}
    assert me.post("/api/invoices/send", json=send).status_code == 409  # not tested yet
    assert me.post(f"/api/smtp/{account_id}/test").json()["status"] == "ok"
    assert me.post("/api/invoices/send", json=send).status_code == 200
    sender.run_account(settings_uuid(account_id))
    to, raw = smtp.messages[-1]
    mail = message_from_bytes(raw, policy=policy.default)
    assert to == "ravi@example.org" and mail["Subject"] == "Invoice INV-0001 from Meera Foods"
    pdf = next(mail.iter_attachments()).get_content()
    assert pdf.startswith(b"%PDF")
    assert me.get(f"/api/invoices/{inv}/pdf").content == pdf

    url = me.get(f"/api/invoices/{inv}").json()["url"]
    token = url.rsplit("/", 1)[1]
    public = visitor.get(f"/api/public/invoices/{token}")
    assert public.json()["total"] == "361.50" and public.json()["paid"] is False
    assert public.headers["x-robots-tag"] == "noindex"
    assert visitor.get(f"/api/public/invoices/{token}/pdf").content == pdf
    # Changing the business later must not change what was sent.
    s = me.get("/api/settings").json()
    me.put("/api/settings", json={**s, "name": "New Name", "invoice_prefix": "MF/"})
    assert me.get(f"/api/invoices/{inv}/pdf").content == pdf
    assert visitor.get(f"/api/public/invoices/{token}").json()["business"]["name"] == "Meera Foods"
    assert me.put(f"/api/invoices/{inv}", json={"client_name": "R", "client_email": "r@example.org", "issue_date": "2026-12-24",
                  "items": [{"description": "x", "quantity": "1", "unit_price": "1"}]}).status_code == 409
    me.post(f"/api/invoices/{inv}/paid", json={"paid": True})
    assert visitor.get(f"/api/public/invoices/{token}").json()["paid"] is True

    # Abuse report, then take the page down.
    assert visitor.post("/api/public/abuse", json={"page_url": url, "reason": "scam"}).status_code == 200
    report = admin.get("/api/admin/abuse").json()["rows"][0]
    assert report["page_kind"] == "invoice" and inv in report["take_down_url"]
    admin.post(f"/api/admin/pages/invoice/{inv}/take-down", json={"down": True})
    assert visitor.get(f"/api/public/invoices/{token}").status_code == 404
    assert visitor.get(f"/api/public/invoices/{token}/pdf").status_code == 404

    # Opt out with the link in the email.
    out = re.search(r"/opt-out/(\S+)", mail.get_body(("plain",)).get_content())[1]
    bare = Client()
    bare.headers.pop("X-Clivoy")
    assert bare.post(f"/api/public/opt-out/{out}").status_code == 200
    assert bare.post(f"/api/public/opt-out/{out[:-2]}xx").status_code == 404
    assert "secret" not in admin.get("/api/admin/activity").text


def settings_uuid(value):
    from uuid import UUID
    return UUID(value)


def test_drafts_have_no_public_page(tenant):
    inv = tenant.invoice()
    with system_session() as s:
        token = s.execute(text("SELECT public_token FROM invoices")).scalar()
    assert Client().get(f"/api/public/invoices/{token}").status_code == 404
    assert tenant.http.get(f"/api/invoices/{inv}").json()["url"] is None


def test_smtp_password_is_encrypted_and_never_returned(tenant):
    with system_session() as s:
        a = s.get_one(SmtpAccount, tenant.account)
        assert "smtp-secret-pw" not in a.password_enc
    row = tenant.http.get("/api/smtp").json()[0]
    assert "password" not in str(row.keys()) and "smtp-secret-pw" not in str(row)
    change = {k: row[k] for k in ("label", "from_name", "from_email", "port", "security", "username", "daily_limit")}
    r = tenant.http.put(f"/api/smtp/{tenant.account}", json={**change, "host": "evil.example.net"})
    assert r.status_code == 400 and r.json()["field"] == "password"


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "172.17.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1"])
def test_private_addresses_are_refused(monkeypatch, ip):
    monkeypatch.setattr(net, "settings", lambda: settings().model_copy(update={"allow_private_smtp": False}))
    monkeypatch.setattr(net.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("8.8.8.8", 587)), (0, 0, 0, "", (ip, 587))])
    with pytest.raises(Problem, match="private network"):
        net.safe_address("mail.example.com", 587, net.SMTP_PORTS)
    with pytest.raises(Problem, match="Use port"):
        net.safe_address("mail.example.com", 6379, net.SMTP_PORTS)


def test_connection_goes_to_the_checked_address(monkeypatch):
    """The name is looked up once, so a second DNS answer cannot redirect the connection."""
    monkeypatch.setattr(net, "settings", lambda: settings().model_copy(update={"allow_private_smtp": False}))
    monkeypatch.setattr(net.socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", ("8.8.8.8", 587))])
    seen = []

    def refuse(address, timeout):
        seen.append(address)
        raise ConnectionRefusedError
    monkeypatch.setattr(net.socket, "create_connection", refuse)
    with pytest.raises(ConnectionRefusedError):
        net.PinnedSMTP("mail.example.com", 587, "starttls")
    assert seen == [("8.8.8.8", 587)]


def test_production_refuses_unsafe_settings():
    good = dict(environment="production", database_url="x", encryption_keys="x", link_signing_key="k" * 32,
                public_url="https://clivoy.example", system_smtp_security="ssl", allow_private_smtp=False)
    Settings(**good)
    for bad in ({"allow_private_smtp": True}, {"public_url": "http://x"}, {"system_smtp_security": "none"}, {"link_signing_key": "short"}, {"outside_test_url": "http://x"}):
        with pytest.raises(ValueError):
            Settings(**{**good, **bad})


def test_admin_needs_the_second_step_and_codes_work_once(admin):
    http = Client()
    assert http.post("/api/admin/auth/login", json={"email": "admin@example.com", "password": PASSWORD}).json() == {"needs_setup": False}
    assert http.get("/api/admin/customers").status_code == 401
    assert http.post("/api/admin/auth/two-step/setup").status_code == 409
    assert http.post("/api/admin/auth/two-step/verify", json={"code": admin.code}).status_code == 401
    assert http.get("/api/admin/customers").status_code == 401


def test_password_reset(tenant, outbox):
    c = Client()
    assert c.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json() == {"ok": True}
    assert outbox == []
    c.post("/api/auth/forgot", json={"email": tenant.email})
    first = link_token(outbox[-1])
    c.post("/api/auth/forgot", json={"email": tenant.email})
    second = link_token(outbox[-1])
    assert c.post("/api/auth/set-password", json={"token": first, "password": "another password"}).status_code == 410
    with system_session() as s:
        assert second not in [t.token_hash for t in s.scalars(select(AuthToken))]
    assert c.post("/api/auth/set-password", json={"token": second, "password": "another password"}).status_code == 200
    assert tenant.http.get("/api/invoices").status_code == 401  # old sign-ins end


def test_expired_link_is_refused(tenant, outbox):
    c = Client()
    c.post("/api/auth/forgot", json={"email": tenant.email})
    with system_session() as s:
        s.execute(text("UPDATE auth_tokens SET expires_at = now() - interval '1 second'"))
        s.commit()
    assert c.post("/api/auth/set-password", json={"token": link_token(outbox[-1]), "password": PASSWORD}).status_code == 410


def test_login_attempts_are_limited(tenant):
    c = Client()
    codes = [c.post("/api/auth/login", json={"email": tenant.email, "password": "wrong"}).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_requests_from_other_sites_are_refused(tenant):
    tenant.http.headers.pop("X-Clivoy")
    assert tenant.http.post("/api/invoices", json={}).status_code == 403
    assert tenant.http.request("DELETE", f"/api/smtp/{tenant.account}").status_code == 403


def test_payment_double_click_adds_one_pack(tenant, admin):
    body = {**PAY, "kind": "extra", "key": uuid4().hex}
    with ThreadPoolExecutor(4) as pool:
        ids = {r.json()["id"] for r in pool.map(lambda _: admin.post(f"/api/admin/customers/{tenant.id}/payments", json=body), range(4))}
    assert len(ids) == 1 and tenant.usage()["extra_left"] == 500


def test_yearly_payment_and_plan_change(tenant, admin):
    r = admin.post(f"/api/admin/customers/{tenant.id}/payments", json={**PAY, "plan_code": "growth", "interval": "yearly",
                   "amount": "5990", "start": "now", "key": uuid4().hex})
    assert r.status_code == 200, r.text
    u = tenant.usage()
    assert (u["plan_name"], u["left"], u["plan_granted"]) == ("Growth", 3000, 3000)
    assert admin.get(f"/api/admin/customers/{tenant.id}").json()["needed_per_day"] == 100


def test_invoice_numbers_are_unique_when_created_together(tenant):
    def make(_):
        from app.invoicing import InvoiceIn
        with system_session() as s:
            biz = lock_business(s, tenant.id)
            n = create(s, biz, InvoiceIn(client_name="x", client_email="x@example.org", issue_date="2026-12-24",
                                         items=[{"description": "x", "quantity": "1", "unit_price": "1"}])).number
            s.commit()
            return n
    with ThreadPoolExecutor(8) as pool:
        numbers = list(pool.map(make, range(24)))
    assert sorted(numbers) == [f"INV-{n:04d}" for n in range(1, 25)]


def test_each_business_has_its_own_numbers(smtp):
    for name in ("A", "B"):
        t = Tenant(name, port=smtp.port)
        t.invoice()
        assert t.http.get("/api/invoices").json()["rows"][0]["number"] == "INV-0001"


def test_money_is_exact(tenant):
    r = tenant.http.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
        "client_name": "x", "client_email": "x@example.org", "issue_date": "2026-12-24",
        "items": [{"description": "a", "quantity": "3", "unit_price": "0.10"}, {"description": "b", "quantity": "1.5", "unit_price": "0.35"}]}})
    assert tenant.http.get(f"/api/invoices/{r.json()['id']}").json()["total"] == "0.83"
    bad = tenant.http.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
        "client_name": "x", "client_email": "x@example.org", "issue_date": "2026-12-24",
        "items": [{"description": "a", "quantity": "1", "unit_price": 0.1}]}})
    assert bad.status_code == 422
    assert money("12345678.5") == "₹1,23,45,678.50" and money("999") == "₹999.00" and money("1000") == "₹1,000.00"


CSV = ("Customer;E-mail;Item;Qty;Rate;Due\n"
       "Ravi;ravi@example.org;Design;2;Rs. 1,500.50;15/01/2099\n"
       "Sita;not-an-email;Design;1;100;\n"
       "Gita;gita@example.org;Design;abc;100;31/31/2026\n")


def test_csv_mapping_errors_and_double_click(tenant):
    r = tenant.http.post("/api/csv/read", files={"file": ("a.csv", CSV.encode("utf-8-sig"))}).json()
    assert r["mapping"]["client_name"] == "Customer" and r["mapping"]["unit_price"] == "Rate" and r["rows"] == 3
    body = {"content": r["content"], "mapping": r["mapping"]}
    rows = tenant.http.post("/api/csv/preview", json=body).json()["rows"]
    assert rows[0]["errors"] == [] and rows[0]["total"] == "3001.00"
    assert rows[1]["errors"] == ["Client email is not a valid email address."]
    assert len(rows[2]["errors"]) == 2 and rows[2]["row"] == 4
    assert tenant.http.post("/api/csv/create", json={**body, "key": "k" * 10}).status_code == 400
    first = tenant.http.post("/api/csv/create", json={**body, "key": "k" * 10, "skip_errors": True}).json()
    again = tenant.http.post("/api/csv/create", json={**body, "key": "k" * 10, "skip_errors": True}).json()
    assert first == again and len(first["ids"]) == 1
    assert len(tenant.http.get("/api/invoices").json()["rows"]) == 1


def test_text_in_an_invoice_cannot_become_html_or_headers(tenant, smtp):
    s = tenant.http.get("/api/settings").json()
    tenant.http.put("/api/settings", json={**s, "name": "Evil\r\nBcc: x@example.net <script>alert(1)</script>"})
    inv = tenant.invoice(notes='<img src="http://127.0.0.1/x">', client_address="<b>x</b>")
    tenant.send(inv)
    sender.run_account(tenant.account)
    mail = message_from_bytes(smtp.messages[0][1], policy=policy.default)
    assert mail["Bcc"] is None and "<script>" not in mail.get_body(("html",)).get_content()


def test_the_website_has_the_same_plans_as_the_app():
    folder = Path(__file__).parent.parent
    copy = folder.parent / "frontend" / "plans.json"
    assert json.loads(copy.read_text()) == json.loads((folder / "settings" / "plans.json").read_text())


def test_the_server_can_test_its_own_email(monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(cli, "send_own", lambda to, *_: sent.append(to))
    assert cli.main(["test-email", "me@example.com"]) == 0 and sent == ["me@example.com"]

    def refuse(*_):
        raise smtplib.SMTPAuthenticationError(535, b"Wrong password")
    monkeypatch.setattr(cli, "send_own", refuse)
    assert cli.main(["test-email", "me@example.com"]) == 1
    assert "Wrong password" in capsys.readouterr().out


def test_admin_changes_the_company_details(admin, tenant):
    details = {"legal_name": " New Name ", "email": "Hello@Example.org", "phone": "", "address": "1 Road\nTown",
               "refund_days": "7", "policies_updated": "2027-02-01"}
    assert admin.put("/api/admin/company", json=details).status_code == 200
    saved = {**details, "legal_name": "New Name", "email": "hello@example.org"}
    assert admin.get("/api/admin/company").json()["details"] == saved
    visitor = Client()
    assert visitor.get("/api/public/site").json()["company"] == saved
    # What is left out follows the file again.
    admin.put("/api/admin/company", json={"phone": "+91 98765 43210"})
    assert visitor.get("/api/public/site").json()["company"] == {"phone": "+91 98765 43210"}
    for wrong in ({"email": "no"}, {"legal_name": " "}, {"phone": "call me"}, {"refund_days": "0"}, {"policies_updated": "soon"}):
        r = admin.put("/api/admin/company", json=wrong)
        assert r.status_code == 422 and r.json()["field"] == next(iter(wrong))


def test_only_the_admin_changes_the_company_details(tenant):
    visitor = Client()
    assert visitor.put("/api/admin/company", json={"legal_name": "Mine"}).status_code == 401
    assert tenant.http.put("/api/admin/company", json={"legal_name": "Mine"}).status_code == 401
    assert visitor.get("/api/public/site").json()["company"] == {}
