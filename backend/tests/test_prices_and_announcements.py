"""What the admin does for all customers at once: change the prices, and write to everybody."""
import re
from datetime import timedelta
from email import message_from_bytes, policy
from uuid import uuid4

import pytest
from sqlalchemy import update

from app import announce, services
from app.config import plans
from app.db import system_session
from app.models import AnnouncementSend
from app.timeutil import now, today
from conftest import Client, Tenant
from test_admin_control import log, mail_server


def site():
    return Client().get("/api/public/site").json()["plans"]


def prices(**more):
    return {"plans": {"starter": {"monthly_price": "6", "monthly_emails": 1200}, "growth": {"monthly_price": "12.50", "monthly_emails": 3000},
                      "business": {"monthly_price": "24.00", "monthly_emails": 8000}},
            "extra": {"price": "4.00", "emails": 600}, "smtp_setup_price": "49.00", "yearly_months_charged": 9, **more}


def pay(admin, t, **more):
    r = admin.post(f"/api/admin/customers/{t.id}/payments", json={"key": uuid4().hex, "kind": "plan", "plan_code": "starter", "interval": "monthly",
                   "amount": "6.00", "paid_on": str(today()), "method": "Cash", "reference": "r", **more})
    assert r.status_code == 200, r.text


def test_new_prices_show_at_once_and_count_for_the_next_payment(admin, tenant):
    before = site()
    assert before == plans() and not admin.get("/api/admin/prices").json()["changed"]
    had = tenant.usage()["plan_granted"]
    r = admin.put("/api/admin/prices", json=prices())
    assert r.status_code == 200 and r.json()["changed"], r.text
    shown = site()
    assert [(p["name"], p["monthly_price"], p["monthly_emails"]) for p in shown["plans"]] == [
        ("Starter", "6.00", 1200), ("Growth", "12.50", 3000), ("Business", "24.00", 8000)]
    assert (shown["extra"], shown["smtp_setup_price"], shown["yearly_months_charged"]) == ({"price": "4.00", "emails": 600}, "49.00", 9)
    assert shown["limits"] == before["limits"] and shown["currency"] == "USD"
    assert tenant.usage()["plan_granted"] == had  # a running plan keeps what it was sold with
    pay(admin, tenant, kind="extra", packs=2)
    assert tenant.usage()["extra_left"] == 1200
    pay(admin, tenant, start="now")
    assert tenant.usage()["plan_granted"] == 1200
    assert any(action == "Prices changed" and "Starter 6.00 for 1200" in detail for _, action, detail in log())
    assert admin.delete("/api/admin/prices").status_code == 200
    assert site() == before == plans()  # and the file itself was never changed


@pytest.mark.parametrize("wrong", [
    {"plans": {"starter": {"monthly_price": "5", "monthly_emails": 1}}}, {"extra": {"price": "-1", "emails": 5}}, {"extra": {"price": "1", "emails": 0}},
    {"smtp_setup_price": "1.999"}, {"smtp_setup_price": "NaN"}, {"yearly_months_charged": 13}])
def test_wrong_prices_are_refused(admin, wrong):
    before = site()
    assert admin.put("/api/admin/prices", json=prices(**wrong)).status_code in (409, 422)
    assert site() == before


@pytest.fixture
def own_mail(admin, smtp):
    assert admin.put("/api/admin/services/email", json=mail_server(smtp)).status_code == 200
    smtp.messages.clear()
    return smtp


def write(admin, news=False, **more):
    data = {"id": uuid4().hex, "subject": "New prices", "message": "Hello,\nour prices change in March. Café Zoë.", "news": news, **more}
    r = admin.post("/api/admin/announcements", json=data)
    return r.json().get("id"), r, data


def run():
    while announce.send_next():
        pass


def counts(admin, id):
    return {k: n for k, n in admin.get(f"/api/admin/announcements/{id}").json()["counts"].items() if n}


def test_everyone_gets_their_own_email_once(admin, own_mail):
    people = [Tenant(f"Shop {n}", port=own_mail.port) for n in range(3)]
    gone = Tenant("Suspended", port=own_mail.port)
    admin.put(f"/api/admin/customers/{gone.id}", json={"status": "suspended"})
    assert admin.get("/api/admin/announcements").json()["customers"] == 3
    id, r, data = write(admin)
    assert r.status_code == 200 and admin.post("/api/admin/announcements", json=data).json()["id"] == id  # a second click
    assert counts(admin, id) == {"waiting": 3}
    run()
    run()
    assert sorted(to for to, _ in own_mail.messages) == sorted(p.email for p in people)
    raw = own_mail.messages[0][1]
    raw.decode("ascii")
    m = message_from_bytes(raw, policy=policy.default)
    assert m["Subject"] == "New prices" and m["From"] == "hello@example.com" and m["Date"] and m["Message-ID"]
    assert "Café Zoë" in m.get_content() and "has a Clivoy account" in m.get_content()
    assert m["List-Unsubscribe"] is None and "Stop news" not in m.get_content()  # a notice reaches everyone
    assert counts(admin, id) == {"accepted": 3} and people[0].usage()["used"] == 0
    assert ("admin", "Email to all customers", "3: New prices") in log()


def test_news_can_be_stopped_but_notices_still_arrive(admin, own_mail):
    a, b = Tenant("A", port=own_mail.port), Tenant("B", port=own_mail.port)
    write(admin, news=True)
    run()
    m = next(message_from_bytes(raw, policy=policy.default) for to, raw in own_mail.messages if to == a.email)
    token = re.search(r"/opt-out/(\S+)", m.get_content())[1]
    assert m["List-Unsubscribe"] == f"<http://localhost:3000/api/public/opt-out/{token}>" and m["List-Unsubscribe-Post"]
    plain = Client()
    del plain.headers["X-Clivoy"]
    assert plain.get(f"/api/public/opt-out/{token}").json() == {"email": a.email, "business": "Clivoy", "news": True}
    assert plain.post(f"/api/public/opt-out/{token}").status_code == plain.post(f"/api/public/opt-out/{token}").status_code == 200
    assert plain.get(f"/api/public/opt-out/{token}x").status_code == 404
    own_mail.messages.clear()
    shown = admin.get("/api/admin/announcements").json()
    assert (shown["customers"], shown["news_readers"]) == (2, 1)
    write(admin, news=True)
    run()
    assert [to for to, _ in own_mail.messages] == [b.email]
    write(admin)
    run()
    assert sorted(to for to, _ in own_mail.messages) == sorted([a.email, b.email, b.email])


def test_a_refused_address_does_not_stop_the_others(admin, own_mail):
    a, b = Tenant("A", port=own_mail.port), Tenant("B", port=own_mail.port)
    own_mail.rcpt_reply[a.email] = b"550 5.1.1 No such user"
    id, *_ = write(admin)
    run()
    assert counts(admin, id) == {"accepted": 1, "failed": 1}
    row = next(x for x in admin.get(f"/api/admin/announcements/{id}").json()["sends"] if x["to"] == a.email)
    assert "No such user" in row["detail"] and row["business"] == "A"
    own_mail.rcpt_reply.clear()
    assert admin.post(f"/api/admin/announcements/{id}/next", json={"do": "retry"}).status_code == 200
    run()
    assert counts(admin, id) == {"accepted": 2} and [to for to, _ in own_mail.messages].count(b.email) == 1


def test_it_waits_when_the_mail_server_refuses_to_work(admin, own_mail):
    Tenant("A", port=own_mail.port), Tenant("B", port=own_mail.port)
    id, *_ = write(admin)
    own_mail.refuse_login = True
    run()
    d = admin.get(f"/api/admin/announcements/{id}").json()
    assert "password" in d["paused"] and d["counts"]["waiting"] == 2 and not own_mail.messages
    assert admin.get("/api/admin/dashboard").json()["paused_announcements"] == 1
    own_mail.refuse_login, own_mail.data_reply = False, b"451 4.7.1 Hourly limit reached"
    admin.post(f"/api/admin/announcements/{id}/next", json={"do": "continue"})
    run()
    d = admin.get(f"/api/admin/announcements/{id}").json()
    assert "Hourly limit" in d["paused"] and d["counts"]["waiting"] == 2
    own_mail.data_reply = b"250 OK"
    own_mail.messages.clear()
    admin.post(f"/api/admin/announcements/{id}/next", json={"do": "continue"})
    run()
    assert counts(admin, id) == {"accepted": 2} and len(own_mail.messages) == 2


def test_an_unclear_result_is_never_sent_again(admin, own_mail):
    Tenant("A", port=own_mail.port)
    id, *_ = write(admin)
    own_mail.drop_after_data = True
    run()
    own_mail.drop_after_data = False
    admin.post(f"/api/admin/announcements/{id}/next", json={"do": "retry"})
    run()
    assert counts(admin, id) == {"unknown": 1} and len(own_mail.messages) == 1


def test_a_worker_that_stopped_leaves_an_unclear_result(admin, own_mail, monkeypatch):
    Tenant("A", port=own_mail.port)
    id, *_ = write(admin)

    def die(*_):
        raise SystemExit
    with monkeypatch.context() as m, pytest.raises(SystemExit):
        m.setattr(services, "send_own", die)
        announce.send_next()
    announce.mark_stuck()
    assert counts(admin, id) == {"waiting": 1} and not announce.send_next()
    with system_session() as s:
        s.execute(update(AnnouncementSend).values(at=now() - timedelta(minutes=16)))
        s.commit()
    announce.mark_stuck()
    assert counts(admin, id) == {"unknown": 1}


def test_stop_and_changes_after_sending_started(admin, own_mail):
    a, b, c = (Tenant(n, port=own_mail.port) for n in "ABC")
    id, *_ = write(admin)
    admin.put(f"/api/admin/customers/{a.id}", json={"status": "suspended"})
    admin.put(f"/api/admin/customers/{b.id}/contact", json={"login_email": "new@example.org"})
    assert admin.post(f"/api/admin/customers/{c.id}/delete", json={"name": "C"}).status_code == 200  # takes the waiting email along
    assert announce.send_next()
    assert [to for to, _ in own_mail.messages] == ["new@example.org"] and counts(admin, id) == {"accepted": 1, "left_out": 1}
    id, *_ = write(admin)
    admin.post(f"/api/admin/announcements/{id}/next", json={"do": "stop"})
    assert not announce.send_next() and counts(admin, id) == {"left_out": 1}


def test_nobody_else_can_do_this(admin, tenant):
    id, *_ = write(admin)
    for http in (tenant.http, Client()):
        for method, url, body in (("GET", "prices", None), ("PUT", "prices", prices()), ("DELETE", "prices", None), ("GET", "announcements", None),
                                  ("POST", "announcements", {"id": uuid4().hex, "subject": "x", "message": "x", "news": False}),
                                  ("GET", f"announcements/{id}", None), ("POST", f"announcements/{id}/next", {"do": "stop"})):
            assert http.request(method, f"/api/admin/{url}", json=body).status_code == 401, (method, url)


def test_nobody_to_write_to(admin, own_mail):
    _, r, _ = write(admin)
    assert r.status_code == 409 and admin.get("/api/admin/announcements").json()["rows"] == []
