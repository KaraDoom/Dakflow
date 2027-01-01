"""Counting, duplicates, limits and unclear results."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app import ledger, sender
from app.bounces import Bounce, apply, parse
from app.db import system_session
from app.models import Allowance, Batch, Control, Send, SmtpAccount, Subscription, Suppression
from app.timeutil import add_months, now
from conftest import Tenant


def test_accepted_email_is_counted_once_and_not_called_delivered(tenant, smtp):
    inv = tenant.invoice(to="ravi@example.org")
    assert tenant.send(inv).status_code == 200
    assert (tenant.usage()["held"], tenant.usage()["left"]) == (1, 999)
    sender.run_account(tenant.account)
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 1
    u = tenant.usage()
    assert (u["used"], u["held"], u["left"]) == (1, 0, 999)
    row = tenant.http.get(f"/api/invoices/{inv}").json()
    assert row["status"] == "sent" and row["payment_status"] == "unpaid"
    assert row["sends"][0]["status"] == "accepted" and row["sends"][0]["response"] == "2.0.0 OK queued"
    assert [e.kind for e in tenant.ledger()] == ["grant", "hold", "deduct"]


def test_server_without_a_password(tenant, smtp):
    with system_session() as s:
        s.get_one(SmtpAccount, tenant.account).username = ""
        s.commit()
    tenant.send(tenant.invoice())
    sender.run_account(tenant.account)
    assert tenant.sends()[0].status == "accepted"


def test_double_click_and_two_tabs_send_once(tenant, smtp):
    inv, key = tenant.invoice(), uuid4().hex
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: tenant.send(inv, key=key), range(8)))
    assert {r.status_code for r in replies} == {200}
    assert len({r.json()["batch_id"] for r in replies}) == 1
    assert tenant.send(inv).status_code == 409  # a second tab has another key
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 1 and tenant.usage()["used"] == 1


def test_parallel_workers_send_each_email_once(tenant, smtp):
    ids = [tenant.invoice(to=f"c{n}@example.org") for n in range(12)]
    assert tenant.send(*ids).status_code == 200
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda _: sender.run_account(tenant.account), range(6)))
    assert sorted(m[0] for m in smtp.messages) == sorted(f"c{n}@example.org" for n in range(12))
    assert tenant.usage()["used"] == 12


def test_claims_never_overlap(tenant):
    """Even without the per-account lock, the database gives each email to one worker."""
    tenant.send(*[tenant.invoice(to=f"c{n}@example.org") for n in range(10)])
    with ThreadPoolExecutor(8) as pool:
        got = [x for x in pool.map(lambda _: sender.claim(tenant.account), range(14)) if x]
    assert len(got) == len(set(got)) == 10


def test_rejected_email_is_not_counted_and_address_is_blocked(tenant, smtp):
    smtp.rcpt_reply["gone@example.org"] = b"550 5.1.1 No such user"
    inv = tenant.invoice(to="gone@example.org")
    tenant.send(inv)
    sender.run_account(tenant.account)
    u = tenant.usage()
    assert (u["used"], u["held"], u["left"]) == (0, 0, 1000)
    x = tenant.sends()[0]
    assert (x.status, x.server_code, x.server_response) == ("failed", 550, "5.1.1 No such user")
    r = tenant.send(inv)
    assert r.status_code == 409 and "bounced before" in r.json()["message"]


def test_policy_rejection_does_not_block_the_address(tenant, smtp):
    smtp.rcpt_reply["ok@example.org"] = b"550 5.7.1 Blocked for spam"
    tenant.send(tenant.invoice(to="ok@example.org"))
    sender.run_account(tenant.account)
    with system_session() as s:
        assert s.scalars(select(Suppression)).all() == []


def test_temporary_error_waits_then_gives_up_without_counting(tenant, smtp):
    smtp.rcpt_reply["busy@example.org"] = b"451 4.3.0 Try later"
    tenant.send(tenant.invoice(to="busy@example.org"))
    for attempt in range(1, 4):
        sender.run_account(tenant.account)
        x = tenant.sends()[0]
        assert x.attempts == attempt
        if attempt < 3:
            assert x.status == "queued" and x.not_before > now()
            with system_session() as s:
                s.execute(update(Send).values(not_before=None))
                s.commit()
    assert x.status == "failed" and tenant.usage()["left"] == 1000


def test_lost_connection_after_data_is_unknown_and_never_repeated(tenant, smtp):
    smtp.drop_after_data = True
    inv = tenant.invoice()
    tenant.send(inv)
    sender.run_account(tenant.account)
    smtp.drop_after_data = False
    for _ in range(3):
        sender.run_account(tenant.account)
        sender.mark_stuck()
    assert len(smtp.messages) == 1
    assert tenant.sends()[0].status == "unknown"
    assert tenant.http.get(f"/api/invoices/{inv}").json()["status"] == "unknown"
    assert (tenant.usage()["held"], tenant.usage()["used"]) == (1, 0)
    assert tenant.send(inv).status_code == 409


@pytest.mark.parametrize("was_sent,used,left,status", [(True, 1, 999, "sent"), (False, 0, 1000, "failed")])
def test_customer_settles_an_unknown_email(tenant, smtp, was_sent, used, left, status):
    smtp.drop_after_data = True
    inv = tenant.invoice()
    tenant.send(inv)
    sender.run_account(tenant.account)
    url = f"/api/emails/{tenant.sends()[0].id}/resolve"
    assert tenant.http.post(url, json={"was_sent": was_sent}).status_code == 200
    assert tenant.http.post(url, json={"was_sent": not was_sent}).status_code == 409
    u = tenant.usage()
    assert (u["used"], u["held"], u["left"]) == (used, 0, left)
    assert tenant.http.get(f"/api/invoices/{inv}").json()["status"] == status


def test_worker_crash_leaves_unknown_not_a_second_email(tenant, smtp):
    tenant.send(tenant.invoice())
    assert sender.claim(tenant.account)  # the worker dies here
    sender.run_account(tenant.account)
    assert smtp.messages == [] and sender.mark_stuck() == 0
    with system_session() as s:
        s.execute(update(Send).values(claimed_at=now() - timedelta(minutes=11)))
        s.commit()
    assert sender.mark_stuck() == 1
    sender.run_account(tenant.account)
    assert smtp.messages == [] and tenant.sends()[0].status == "unknown"


def test_parallel_batches_cannot_pass_the_plan_limit(smtp):
    t = Tenant(emails=10, port=smtp.port)
    groups = [[t.invoice(to=f"g{g}n{n}@example.org") for n in range(4)] for g in range(5)]
    with ThreadPoolExecutor(5) as pool:
        codes = [r.status_code for r in pool.map(lambda g: t.send(*g), groups)]
    assert sorted(codes) == [200, 200, 409, 409, 409]
    assert (t.usage()["left"], t.usage()["held"]) == (2, 8)


def test_no_new_sends_at_100_percent_and_warning_at_80(smtp, outbox):
    t = Tenant(emails=5, port=smtp.port)
    t.send(*[t.invoice(to=f"c{n}@example.org") for n in range(3)])
    assert t.usage()["warn"] is False and sender.usage_warnings() == []
    t.send(t.invoice())
    assert t.usage()["percent"] == 80 and t.usage()["warn"] is True
    assert [w[0] for w in sender.usage_warnings()] == [t.email]
    assert sender.usage_warnings() == []  # once a month only
    t.send(t.invoice())
    assert t.send(t.invoice()).status_code == 409


def test_resend_is_counted_and_uses_the_same_file(tenant, smtp):
    inv = tenant.invoice()
    for _ in range(2):
        assert tenant.send(inv).status_code == 200
        sender.run_account(tenant.account)
    a, b = tenant.sends()
    assert a.file_id == b.file_id and a.message_id != b.message_id and tenant.usage()["used"] == 2


def test_cancel_returns_held_emails(tenant):
    tenant.send(*[tenant.invoice(to=f"c{n}@example.org") for n in range(3)])
    batch = tenant.sends()[0].batch_id
    assert tenant.http.post(f"/api/batches/{batch}/cancel").json() == {"cancelled": 3}
    assert (tenant.usage()["held"], tenant.usage()["left"]) == (0, 1000)


def test_business_daily_limit(smtp):
    t = Tenant(daily_limit=2, port=smtp.port)
    t.send(*[t.invoice(to=f"c{n}@example.org") for n in range(4)])
    sender.run_account(t.account)
    assert len(smtp.messages) == 2
    with system_session() as s:  # the next day
        s.execute(update(Send).where(Send.status == "accepted").values(claimed_at=now() - timedelta(days=1)))
        s.commit()
    sender.run_account(t.account)
    assert len(smtp.messages) == 4


def test_provider_limit_pauses_until_tomorrow_without_switching(tenant, smtp):
    with system_session() as s:
        first = s.get_one(SmtpAccount, tenant.account)
        other = SmtpAccount(business_id=tenant.id, label="Other", from_name="x", from_email="x@example.com", host="127.0.0.1",
                            port=smtp.port, security="none", username="u", password_enc=first.password_enc, daily_limit=100, status="ok",
                            spf="pass", dkim="pass", dmarc="pass")
        s.add(other)
        s.commit()
        other_id = other.id
    smtp.data_reply = b"550 5.4.5 Daily user sending limit exceeded"
    tenant.send(tenant.invoice())
    sender.run_account(tenant.account)
    sender.run_account(other_id)
    x = tenant.sends()[0]
    assert x.status == "queued" and x.smtp_account_id == tenant.account and len(smtp.messages) == 1
    with system_session() as s:
        assert s.get_one(SmtpAccount, tenant.account).paused_until > now()
    assert tenant.account not in sender.due_accounts()
    assert tenant.usage()["held"] == 1


def test_account_daily_limit_setting(tenant, smtp):
    with system_session() as s:
        s.get_one(SmtpAccount, tenant.account).daily_limit = 1
        s.commit()
    tenant.send(*[tenant.invoice(to=f"c{n}@example.org") for n in range(2)])
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 1
    assert tenant.http.get("/api/smtp").json()[0]["pause_reason"] == "daily limit"


def test_stop_all_and_suspension_stop_running_batches(tenant, smtp, admin, monkeypatch):
    tenant.send(*[tenant.invoice(to=f"c{n}@example.org") for n in range(6)])
    real, sent = sender.transmit, []

    def transmit(*args):
        sent.append(1)
        if len(sent) == 2:
            assert admin.post("/api/admin/stop-all", json={"on": True}).status_code == 200
        if len(sent) == 4:
            assert admin.put(f"/api/admin/customers/{tenant.id}", json={"status": "suspended"}).status_code == 200
        return real(*args)
    monkeypatch.setattr(sender, "transmit", transmit)
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 2
    admin.post("/api/admin/stop-all", json={"on": False})
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 4
    assert tenant.send(tenant.sends()[0].invoice_id.__str__()).status_code == 403
    admin.put(f"/api/admin/customers/{tenant.id}", json={"status": "active"})
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 6 and tenant.usage()["used"] == 6


def test_wrong_password_stops_the_account_and_keeps_the_queue(tenant, smtp):
    smtp.refuse_login = True
    tenant.send(tenant.invoice())
    sender.run_account(tenant.account)
    row = tenant.http.get("/api/smtp").json()[0]
    assert row["status"] == "failed" and row["waiting"] == 1 and tenant.sends()[0].attempts == 0


def report(send_id, status="5.1.1", action="failed", code=None, words="Sorry"):
    return (f"From: MAILER-DAEMON@mx.example\r\nSubject: Undelivered\r\nMIME-Version: 1.0\r\n"
            f'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\r\n\r\n'
            f"--b\r\nContent-Type: text/plain\r\n\r\n{words}\r\n"
            f"--b\r\nContent-Type: message/delivery-status\r\n\r\nReporting-MTA: dns; mx.example\r\n\r\n"
            f"Final-Recipient: rfc822; x@example.org\r\nAction: {action}\r\nStatus: {status}\r\n"
            f"Diagnostic-Code: {code or f'smtp; 550 {status} No such user'}\r\n\r\n"
            f"--b\r\nContent-Type: message/rfc822\r\n\r\nX-Clivoy-ID: {send_id}\r\nSubject: Invoice\r\n\r\nHi\r\n--b--\r\n").encode()


def test_bounce_messages_are_understood():
    i = uuid4()
    assert parse(report(i)) == Bounce(i, "hard", "5.1.1 smtp; 550 5.1.1 No such user")
    assert parse(report(i, "5.2.2")).kind == parse(report(i, "5.7.1")).kind == "soft"
    assert parse(report(i, "4.4.1", "delayed")) is None
    assert parse(report("nonsense")) is None
    assert parse(b"Subject: hello\r\n\r\nhi") is None


def test_bounce_without_a_reason_shows_the_words_and_blocks_nobody(tenant, smtp):
    i = uuid4()
    words = "This is the mail system at mx.example.\r\n\r\nYour message was rejected: 554 the sending domain has no SPF record"
    b = parse(report(i, "5.0.0", code="smtp; 5.0.0", words=words))
    assert b.kind == "soft" and "the sending domain has no SPF record" in b.detail and "mail system" not in b.detail
    assert parse(report(i, "5.0.0", code="x")).detail == "5.0.0 x Sorry"
    assert parse(report(i, "5.0.0", code="smtp; 550 mailbox does not exist")).kind == "hard"
    assert parse(report(i, "5.0.0", code="smtp; 550 blocked, user unknown to our spam policy")).kind == "soft"
    for status in ("5.3.4", "5.4.1", "5.6.0", "5.7.26"):
        assert parse(report(i, status, code="smtp; 550 refused by the server")).kind == "soft"
    tenant.send(tenant.invoice(to="strict@example.org"))
    sender.run_account(tenant.account)
    assert apply(tenant.id, Bounce(tenant.sends()[0].id, b.kind, b.detail))
    assert tenant.send(tenant.invoice(to="strict@example.org")).status_code == 200


def test_spam_block_by_the_senders_own_server_is_explained():
    """The report that Namecheap's hosting really sent, with another address."""
    i = uuid4()
    raw = f"""From: Mail Delivery System <Mailer-Daemon@premium334.web-hosting.com>
Subject: Mail delivery failed: returning message to sender
MIME-Version: 1.0
Content-Type: multipart/report; report-type=delivery-status; boundary="b"

--b
Content-type: text/plain; charset=us-ascii

This message was created automatically by mail delivery software.

A message that you sent could not be delivered to one or more of its
recipients. This is a permanent error. The following address(es) failed:

  x@example.org
    Message discarded as high-probability spam
--b
Content-type: message/delivery-status

Reporting-MTA: dns; premium334.web-hosting.com

Action: failed
Final-Recipient: rfc822;x@example.org
Status: 5.0.0

--b
Content-type: message/rfc822

X-Clivoy-ID: {i}
Subject: Your appointment

Hi
--b--
""".replace("\n", "\r\n").encode()
    b = parse(raw)
    assert b.send_id == i and b.kind == "soft"  # the address is not blocked
    assert b.detail.startswith("The sending mail server (premium334.web-hosting.com) stopped this email as spam.")
    assert b.detail.endswith("Message discarded as high-probability spam")
    far = parse(raw.replace(b"Status: 5.0.0", b"Remote-MTA: dns; mx.example.org\r\nStatus: 5.0.0"))
    assert far.detail.startswith("The recipient\u2019s mail server (mx.example.org) refused this email as spam.")


def test_address_is_unblocked_after_a_bounce_but_never_after_an_opt_out(tenant, smtp):
    inv = tenant.invoice(to="late@example.org")
    tenant.send(inv)
    sender.run_account(tenant.account)
    apply(tenant.id, Bounce(tenant.sends()[0].id, "hard", "5.1.1"))
    other = Tenant("Other", port=smtp.port)
    unblock = lambda t, to: t.http.post("/api/blocked/remove", json={"email": to}).status_code
    assert unblock(other, "late@example.org") == 404
    assert tenant.http.get(f"/api/invoices/{inv}").json()["sends"][0]["blocked"] is True
    assert unblock(tenant, "Late@Example.org") == 200 and unblock(tenant, "late@example.org") == 404
    assert tenant.http.get(f"/api/invoices/{inv}").json()["sends"][0]["blocked"] is False
    assert tenant.send(tenant.invoice(to="late@example.org")).status_code == 200
    with system_session() as s:
        s.add(Suppression(business_id=tenant.id, email="stop@example.org", reason="opt_out"))
        s.commit()
    assert unblock(tenant, "stop@example.org") == 409
    assert tenant.send(tenant.invoice(to="stop@example.org")).status_code == 409


def test_late_bounce_stays_counted_and_blocks_the_address(tenant, smtp):
    tenant.send(tenant.invoice(to="late@example.org"))
    sender.run_account(tenant.account)
    x = tenant.sends()[0]
    other = Tenant("Other", port=smtp.port)
    assert not apply(other.id, Bounce(x.id, "hard", ""))  # another business's inbox cannot affect it
    assert apply(tenant.id, Bounce(x.id, "hard", "5.1.1")) and not apply(tenant.id, Bounce(x.id, "hard", "5.1.1"))
    assert tenant.usage()["used"] == 1
    assert tenant.sends()[0].status == "accepted" and tenant.sends()[0].bounced_at
    assert tenant.send(tenant.invoice(to="late@example.org")).status_code == 409


def test_batch_pauses_above_5_percent_only_after_enough_emails(tenant, smtp, admin):
    tenant.send(*[tenant.invoice(to=f"c{n}@example.org") for n in range(45)])
    with system_session() as s:  # accept 39, then 41
        s.get_one(SmtpAccount, tenant.account).daily_limit = 39
        s.commit()
    sender.run_account(tenant.account)
    done = [x for x in tenant.sends() if x.status == "accepted"]
    assert len(done) == 39
    for x in done[:3]:
        apply(tenant.id, Bounce(x.id, "hard", ""))
    with system_session() as s:
        assert s.scalar(select(Batch.paused_reason)) == ""
        a = s.get_one(SmtpAccount, tenant.account)
        a.daily_limit, a.paused_until = 1000, None
        s.commit()
    sender.run_account(tenant.account)
    with system_session() as s:
        batch = s.scalars(select(Batch)).one()
        assert batch.paused_reason == "bounces"
    assert sum(x.status == "accepted" for x in tenant.sends()) == 40
    assert admin.post(f"/api/admin/batches/{batch.id}/resume").status_code == 200
    sender.run_account(tenant.account)
    assert sum(x.status == "accepted" for x in tenant.sends()) == 45


def test_plan_emails_go_first_and_expire_while_extras_stay(smtp, admin):
    t = Tenant(emails=3, port=smtp.port)
    r = admin.post(f"/api/admin/customers/{t.id}/payments", json={"key": uuid4().hex, "kind": "extra", "amount": "149",
                   "paid_on": "2026-12-01", "method": "UPI", "reference": "x"})
    assert r.status_code == 200, r.text
    t.send(t.invoice())
    assert (t.usage()["plan_left"], t.usage()["extra_left"]) == (2, 500)
    end = add_months(now(), 1) + timedelta(minutes=1)
    with system_session() as s:
        ledger.lock_business(s, t.id)
        ledger.refresh(s, t.id, end)
        u = ledger.usage(s, t.id, end)
        assert (u.plan_name, u.left) == (None, 0)  # extras wait until the plan is renewed
        sub = s.scalars(select(Subscription)).one()
        sub.months, sub.ends_at = 2, add_months(sub.starts_at, 2)
        s.flush()
        ledger.refresh(s, t.id, end)
        u = ledger.usage(s, t.id, end)
        assert (u.plan_left, u.extra_left) == (3, 500)
        s.commit()
    assert [e.available for e in t.ledger("expire")] == [-2]


def test_yearly_plan_gives_emails_month_by_month(smtp):
    t = Tenant(emails=100, port=smtp.port)
    with system_session() as s:
        sub = s.scalars(select(Subscription)).one()
        sub.months, sub.ends_at = 12, add_months(sub.starts_at, 12)
        s.flush()
        ledger.lock_business(s, t.id)
        for month in range(12):
            at = add_months(sub.starts_at, month) + timedelta(hours=1)
            ledger.refresh(s, t.id, at)
            ledger.refresh(s, t.id, at)
            assert ledger.usage(s, t.id, at).left == 100
        ledger.refresh(s, t.id, add_months(sub.starts_at, 13))
        assert len(s.scalars(select(Allowance)).all()) == 12
        assert ledger.usage(s, t.id, add_months(sub.starts_at, 13)).left == 0


def test_history_cannot_be_edited(tenant, database):
    for sql in ("UPDATE ledger SET available = 9", "DELETE FROM ledger", "DELETE FROM payments", "UPDATE activity SET action = 'x'"):
        with system_session() as s, pytest.raises(DBAPIError, match="permission denied"):
            s.execute(text(sql))
    with database.connect() as c, pytest.raises(DBAPIError, match="cannot be changed"):
        c.execute(text("UPDATE ledger SET available = 9"))
