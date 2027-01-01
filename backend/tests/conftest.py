import os
import socketserver
import threading
from datetime import timedelta
from uuid import uuid4

from cryptography.fernet import Fernet

# With `pytest -n 4`, each worker gets its own database.
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
OWNER = os.environ.get("TEST_OWNER_DATABASE_URL", "postgresql+psycopg://clivoy_owner:dev@localhost:5432/clivoy_test")
APP = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://clivoy_app:dev@localhost:5432/clivoy_test")
REDIS = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379")
assert OWNER.endswith("_test") and APP.endswith("_test"), "tests erase the database, so its name must end in _test"
OWNER, APP = f"{OWNER}_{WORKER}", f"{APP}_{WORKER}"
os.environ.update(
    ENVIRONMENT="test", DATABASE_URL=APP, MIGRATION_DATABASE_URL=OWNER,
    REDIS_URL=f"{REDIS}/{15 - int(WORKER[2:])}",
    ENCRYPTION_KEYS=Fernet.generate_key().decode(), LINK_SIGNING_KEY="t" * 40, PUBLIC_URL="http://localhost:3000",
    ALLOW_PRIVATE_SMTP="true", SENDER_CHECKS="true", CHECK_INBOX_EMAIL="", ADMIN_NOTIFY_EMAIL="admin@example.com")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, select, text

from app import ledger, tasks
from app.api import common
from app.config import limits, plan
from app.db import system_session
from app.main import app
from app.models import Admin, Allowance, Business, LedgerEntry, Payment, Send, SmtpAccount, User
from app.security import encrypt, hash_password
from app.timeutil import now, today

PASSWORD = "correct horse battery"
HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def database():
    url = make_url(OWNER)
    with create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{url.database}"'))
    command.upgrade(Config("alembic.ini"), "head")
    yield create_engine(url)


@pytest.fixture(autouse=True)
def clean(database, monkeypatch):
    with database.begin() as c:
        names = c.execute(text("SELECT string_agg(quote_ident(tablename), ',') FROM pg_tables WHERE schemaname='public' "
                               "AND tablename <> 'alembic_version'")).scalar()
        c.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        c.execute(text("INSERT INTO controls (id, stop_all) VALUES (1, false)"))
    common._redis().flushdb()
    outbox = []
    monkeypatch.setattr(tasks.system_email, "delay", lambda *a: outbox.append(a))
    monkeypatch.setattr(tasks.send_account, "delay", lambda *a: None)
    # No waiting between emails, except in the tests that are about it.
    monkeypatch.setitem(limits(), "send_gap_min_seconds", 0)
    monkeypatch.setitem(limits(), "send_gap_max_seconds", 0)
    return outbox


@pytest.fixture
def outbox(clean):
    return clean


class FakeSmtp(socketserver.ThreadingTCPServer):
    """An SMTP server whose behaviour each test chooses."""
    allow_reuse_address = daemon_threads = True

    def __init__(self):
        self.messages, self.rcpt_reply, self.data_reply = [], {}, b"250 2.0.0 OK queued"
        self.drop_after_data = self.refuse_login = False
        super().__init__(("127.0.0.1", 0), _Handler)

    @property
    def port(self):
        return self.server_address[1]


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv, say = self.server, lambda b: self.wfile.write(b + b"\r\n")
        say(b"220 fake")
        rcpt, greeted = None, False
        for line in self.rfile:
            verb = line.strip().upper()
            if verb.startswith(b"EHLO"):
                greeted = True
                say(b"250-fake")
                say(b"250 AUTH PLAIN")
            elif verb.startswith(b"AUTH"):
                say(b"535 5.7.8 Bad credentials" if srv.refuse_login else b"235 OK")
            elif verb.startswith(b"MAIL") and not greeted:
                say(b"503 5.5.1 EHLO first")
            elif verb.startswith(b"RCPT"):
                rcpt = line.split(b"<")[1].split(b">")[0].decode()
                say(srv.rcpt_reply.get(rcpt, b"250 OK"))
            elif verb == b"DATA":
                say(b"354 go")
                body = b""
                for part in self.rfile:
                    if part == b".\r\n":
                        break
                    body += part[1:] if part.startswith(b"..") else part
                srv.messages.append((rcpt, body))
                if srv.drop_after_data:
                    return
                say(srv.data_reply)
            elif verb == b"QUIT":
                say(b"221 bye")
                return
            else:
                say(b"250 OK")


@pytest.fixture
def smtp():
    with FakeSmtp() as server:
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        yield server
        server.shutdown()


class Client(TestClient):
    """Sends the header our own web app sends."""

    def __init__(self):
        super().__init__(app, headers={"X-Clivoy": "1"})


class Tenant:
    def __init__(self, name="Asha Studio", emails=1000, daily_limit=5000, port=1):
        slug = uuid4().hex[:8]
        self.email = f"{slug}@example.com"
        with system_session() as s:
            b = Business(id=uuid4(), name=name, email=self.email, address="Pune", upi_id="asha@upi", daily_limit=daily_limit)
            s.add(b)
            s.flush()
            s.add(User(business_id=b.id, email=self.email, password_hash=HASH))
            pay = Payment(id=uuid4(), business_id=b.id, kind="plan", plan_code="starter", interval="monthly", amount=249,
                          paid_on=today(), method="UPI", reference="r1")
            s.add(pay)
            a = SmtpAccount(id=uuid4(), business_id=b.id, label="Main", from_name=name, from_email=f"billing@{slug}.example.com",
                            host="127.0.0.1", port=port, security="none", username="u", password_enc=encrypt("smtp-secret-pw"),
                            daily_limit=10000, status="ok", spf="pass", dkim="pass", dmarc="pass")
            s.add(a)
            s.flush()
            ledger.lock_business(s, b.id)
            ledger.add_plan(s, pay, {**plan("starter"), "monthly_emails": emails}, True)
            s.commit()
            self.id, self.account = b.id, a.id
        self.http = Client()
        assert self.http.post("/api/auth/login", json={"email": self.email, "password": PASSWORD}).status_code == 200

    def zone(self, name: str):
        r = self.http.put("/api/settings", json={"name": "Asha Studio", "email": self.email, "next_invoice_number": 1, "timezone": name})
        assert r.status_code == 200, r.text

    def invoice(self, to="client@example.org", price="100.00", **extra) -> str:
        r = self.http.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
            "client_name": "Ravi", "client_email": to, "issue_date": "2026-12-24",
            "items": [{"description": "Work", "quantity": "1", "unit_price": price}], **extra}})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    def send(self, *ids, key=None):
        return self.http.post("/api/invoices/send", json={
            "key": key or uuid4().hex, "smtp_account_id": str(self.account), "invoice_ids": list(ids)})

    def usage(self):
        return self.http.get("/api/usage").json()["usage"]

    def sends(self) -> list[Send]:
        with system_session() as s:
            return s.scalars(select(Send).where(Send.business_id == self.id).order_by(Send.created_at, Send.id)).all()

    def ledger(self, kind=None):
        with system_session() as s:
            q = select(LedgerEntry).where(LedgerEntry.business_id == self.id).order_by(LedgerEntry.id)
            return s.scalars(q.where(LedgerEntry.kind == kind) if kind else q).all()


@pytest.fixture
def tenant(smtp):
    return Tenant(port=smtp.port)


@pytest.fixture
def admin():
    import pyotp
    with system_session() as s:
        s.add(Admin(email="admin@example.com", password_hash=HASH))
        s.commit()
    http = Client()
    assert http.post("/api/admin/auth/login", json={"email": "admin@example.com", "password": PASSWORD}).json()["needs_setup"]
    http.totp = pyotp.TOTP(http.post("/api/admin/auth/two-step/setup").json()["secret"])
    http.code = http.totp.now()
    assert http.post("/api/admin/auth/two-step/verify", json={"code": http.code}).status_code == 200
    return http
