"""Gaps, reminders, sender checks, DNS records and the daily limit that grows."""
import imaplib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app import domaincheck, pace, render, sender
from app.bounces import Bounce, apply
from app.config import Settings, limits, settings
from app.db import system_session
from app.domaincheck import dns_fixes, read_results, spf_with
from app.models import Activity, Batch, Business, Send, SmtpAccount
from app.timeutil import day_start, now
from conftest import Tenant

PASS = {"spf": "pass", "dkim": "pass", "dmarc": "pass"}
GMAIL = ("From: Shop <billing@shop.in>\r\nAuthentication-Results: mx.google.com;\r\n"
         "       dkim=pass header.i=@shop.in header.s=google header.b=abc;\r\n"
         "       spf=pass (google.com: domain of billing@shop.in designates 1.2.3.4 as permitted sender) smtp.mailfrom=billing@shop.in;\r\n"
         "       dmarc=pass (p=NONE sp=NONE dis=NONE) header.from=shop.in\r\n\r\n")


@pytest.fixture(autouse=True)
def quick_pdf(monkeypatch):
    """These tests send hundreds of invoices and are not about the PDF."""
    monkeypatch.setattr(render, "pdf", lambda *a, **k: b"%PDF-1.7 test")


@pytest.fixture
def gaps(monkeypatch):
    monkeypatch.setitem(limits(), "send_gap_min_seconds", 5)
    monkeypatch.setitem(limits(), "send_gap_max_seconds", 20)


def account(t, **values) -> SmtpAccount:
    with system_session() as s:
        a = s.get_one(SmtpAccount, t.account)
        for k, v in values.items():
            setattr(a, k, v)
        s.commit()
        return a


def later(t, seconds):
    """Let time pass for the gap, without waiting for it."""
    with system_session() as s:
        a = s.get_one(SmtpAccount, t.account)
        a.last_send_at -= timedelta(seconds=seconds)
        a.next_send_at -= timedelta(seconds=seconds)
        s.commit()


def automatic(t):
    with system_session() as s:
        s.get_one(Business, t.id).daily_limit = None
        s.commit()


def queue(t, n):
    r = t.send(*[t.invoice(to=f"c{uuid4().hex[:8]}@example.org") for _ in range(n)])
    assert r.status_code == 200, r.text


def remind(t, when=None, email="guest@example.org"):
    """An appointment whose reminder is due at `when` (now by default)."""
    service = t.http.post("/api/services", json={"name": uuid4().hex[:8], "minutes": 5}).json()["id"]
    with system_session() as s:
        taken = len(s.scalars(select(Send).where(Send.kind == "reminder")).all())
    r = t.http.post("/api/appointments", json={
        "key": uuid4().hex, "service_id": service, "start": (now() + timedelta(days=3, minutes=10 * taken)).isoformat(),
        "smtp_account_id": str(t.account), "client_name": "Guest", "client_email": email})
    assert r.status_code == 200, r.text
    with system_session() as s:
        s.execute(update(Send).where(Send.kind == "reminder", Send.to_email == email).values(not_before=when or now()))
        s.execute(update(Send).where(Send.kind.not_in(["reminder", "invoice"])).values(status="cancelled"))
        s.commit()


def kinds(t, status="accepted"):
    return sorted(x.kind for x in t.sends() if x.status == status)


# --- Gaps and reminders -------------------------------------------------------------------

def test_one_email_then_a_random_wait(tenant, smtp, gaps):
    queue(tenant, 3)
    waits = []
    for n in range(1, 4):
        wait = sender.run_account(tenant.account)
        assert len(smtp.messages) == n
        # A second run, a restart or the scheduler cannot skip the wait, and does not plan another run.
        assert sender.run_account(tenant.account) is None and len(smtp.messages) == n
        assert tenant.account not in sender.due_accounts()
        if n < 3:
            assert 4 < wait <= 20
            waits.append(wait)
            later(tenant, 21)
            assert tenant.account in sender.due_accounts()
        else:
            assert wait is None
    assert waits[0] != waits[1]


def test_gap_uses_the_whole_range(gaps):
    seen = [sender._gap().total_seconds() for _ in range(500)]
    assert 5 <= min(seen) < 7 and 18 < max(seen) <= 20


def test_two_workers_keep_the_gap(tenant, smtp, gaps):
    queue(tenant, 4)
    with ThreadPoolExecutor(6) as pool:
        planned = list(pool.map(lambda _: sender.run_account(tenant.account), range(12)))
    assert len(smtp.messages) == 1 and sum(p is not None for p in planned) == 1


def test_accounts_do_not_wait_for_each_other(smtp, gaps):
    a, b = Tenant(port=smtp.port), Tenant(port=smtp.port)
    queue(a, 2), queue(b, 2)
    sender.run_account(a.account), sender.run_account(b.account)
    assert len(smtp.messages) == 2


def test_reminder_overtakes_a_large_batch(tenant, smtp, gaps):
    queue(tenant, 5)
    sender.run_account(tenant.account)
    remind(tenant)
    later(tenant, 4)
    assert sender.run_account(tenant.account) is None and kinds(tenant) == ["invoice"]  # not in the same burst
    later(tenant, 1.5)
    assert tenant.account in sender.due_accounts()
    sender.run_account(tenant.account)
    assert kinds(tenant) == ["invoice", "reminder"]


def test_booking_confirmation_goes_before_a_batch(tenant, smtp, gaps):
    queue(tenant, 3)
    service = tenant.http.post("/api/services", json={"name": "Cut", "minutes": 30}).json()["id"]
    r = tenant.http.post("/api/appointments", json={
        "key": uuid4().hex, "service_id": service, "start": (now() + timedelta(days=3)).isoformat(),
        "smtp_account_id": str(tenant.account), "client_name": "Guest", "client_email": "guest@example.org"})
    assert r.status_code == 200, r.text
    sender.run_account(tenant.account)
    assert [to for to, _ in smtp.messages] == ["guest@example.org"]
    assert sender.run_account(tenant.account) is None and len(smtp.messages) == 1  # it keeps the normal gap


def test_reminders_pass_our_limits_but_not_the_providers(tenant, smtp):
    automatic(tenant)
    account(tenant, dkim="missing")
    queue(tenant, 12)
    sender.run_account(tenant.account)
    assert kinds(tenant) == ["invoice"] * 10
    row = tenant.http.get("/api/smtp").json()[0]
    assert row["limit_reached"] and row["today_limit"] == 10 and row["paused_until"] is None
    remind(tenant)
    sender.run_account(tenant.account)
    assert kinds(tenant) == ["invoice"] * 10 + ["reminder"]
    account(tenant, daily_limit=11)
    remind(tenant, email="second@example.org")
    sender.run_account(tenant.account)
    assert len(kinds(tenant)) == 11 and account(tenant).pause_reason == "daily limit"


def test_room_is_kept_for_reminders_later_today(tenant, smtp):
    account(tenant, daily_limit=6)
    soon = day_start() + timedelta(days=1) - timedelta(seconds=1)
    remind(tenant, when=soon, email="a@example.org")
    remind(tenant, when=soon, email="b@example.org")
    remind(tenant, when=soon + timedelta(days=1), email="c@example.org")  # tomorrow's takes no room today
    queue(tenant, 6)
    sender.run_account(tenant.account)
    assert kinds(tenant) == ["invoice"] * 4
    assert tenant.http.get("/api/smtp").json()[0]["reminders_today"] == 2


def test_stop_all_suspension_and_zero_also_stop_reminders(tenant, smtp, admin):
    remind(tenant)
    admin.post("/api/admin/stop-all", json={"on": True})
    sender.run_account(tenant.account)
    admin.post("/api/admin/stop-all", json={"on": False})
    for change, back in (({"status": "suspended"}, {"status": "active"}), ({"daily_limit": 0}, {"daily_limit": 100})):
        admin.put(f"/api/admin/customers/{tenant.id}", json=change)
        sender.run_account(tenant.account)
        assert smtp.messages == []
        admin.put(f"/api/admin/customers/{tenant.id}", json=back)
    sender.run_account(tenant.account)
    assert len(smtp.messages) == 1


def test_every_screen_says_when_an_email_waits_until_tomorrow(tenant, smtp):
    automatic(tenant)
    account(tenant, dkim="missing")
    queue(tenant, 9)
    last = tenant.invoice()
    get = lambda path: tenant.http.get(path).json()
    assert get("/api/smtp")[0]["today_left"] == 1
    tenant.send(last)
    assert get(f"/api/invoices/{last}")["sends"][0]["hold"] is None and get("/api/dashboard")["held"] == []
    sender.run_account(tenant.account)
    late = tenant.invoice()
    tenant.send(late)
    hold = get(f"/api/invoices/{late}")["sends"][0]["hold"]
    assert hold["why"] == "limit" and hold["until"] and get("/api/smtp")[0]["today_left"] == 0
    assert get("/api/emails?status=queued")["rows"][0]["hold"] == hold
    assert [(h["count"], h["why"]) for h in get("/api/dashboard")["held"]] == [(1, "limit")]
    remind(tenant)
    row = next(x for x in get("/api/emails?status=queued")["rows"] if x["kind"] == "reminder")
    assert row["hold"] is None  # reminders still go out on time
    account(tenant, status="failed")
    assert get(f"/api/invoices/{late}")["sends"][0]["hold"]["why"] == "account"


def test_no_sign_in_when_nothing_may_be_sent(tenant, smtp, monkeypatch):
    automatic(tenant)
    account(tenant, spf="invalid")
    queue(tenant, 11)
    sender.run_account(tenant.account)
    monkeypatch.setattr(sender, "connect", lambda a: pytest.fail("signed in for nothing"))
    assert sender.run_account(tenant.account) is None and len(smtp.messages) == 10


# --- Reading the header -------------------------------------------------------------------

def read(text, address="billing@shop.in"):
    r = read_results(text.encode(), address, "mx.google.com")
    return r and tuple(r[c] for c in ("spf", "dkim", "dmarc"))


def test_header_results():
    assert read(GMAIL) == ("pass", "pass", "pass")
    assert read(GMAIL.replace("dkim=pass", "dkim=fail").replace("spf=pass", "spf=softfail").replace("dmarc=pass", "dmarc=fail")) == ("invalid",) * 3
    assert read(GMAIL.replace("dkim=pass", "dkim=none").replace("spf=pass", "spf=none").split("       dmarc")[0] + "\r\n") == ("missing",) * 3
    assert read(GMAIL.replace("spf=pass", "spf=temperror")) == (None, "pass", "pass")


def test_pass_for_another_domain_is_not_a_pass():
    other = GMAIL.replace("header.i=@shop.in", "header.i=@shop-in.20230601.gappssmtp.com")
    assert read(other) == ("pass", "invalid", "pass")
    assert read_results(other.encode(), "billing@shop.in", "mx.google.com")["signed_by"] == "shop-in.20230601.gappssmtp.com"
    assert read(GMAIL.replace("smtp.mailfrom=billing@shop.in", "smtp.mailfrom=bounce@sender.net"))[0] == "invalid"
    assert read(GMAIL.replace("header.i=@shop.in", "header.i=@notshop.in"))[1] == "invalid"
    assert read(GMAIL.replace("header.i=@shop.in", "header.i=@mail.shop.in"))[1] == "pass"
    second = GMAIL.replace("       spf=", "       dkim=pass header.d=shop.in;\r\n       spf=", 1)
    assert read(second.replace("header.i=@shop.in", "header.i=@sender.net"))[1] == "pass"  # one good signature is enough


@pytest.mark.parametrize("text", [
    GMAIL.replace("mx.google.com;", "mx.attacker.example;"),
    GMAIL.replace("Shop <billing@shop.in>", "billing@other.in"),
    GMAIL.replace("Authentication-Results: ", "Authentication-Results: mx.other.net; spf=fail\r\nAuthentication-Results: "),
    "From: billing@shop.in\r\n\r\n", "",
])
def test_results_from_elsewhere_are_ignored(text):
    assert read(text) is None


def test_forged_results_below_or_inside_ours_are_ignored():
    ours = "From: billing@shop.in\r\nAuthentication-Results: mx.google.com; spf=fail smtp.mailfrom=%s\r\n"
    forged = GMAIL.split("\r\n", 1)[1]
    assert read(ours % "billing@shop.in" + forged) == ("invalid", "missing", "missing")
    for trick in ('"x; dkim=pass header.d=shop.in"@shop.in', "x (; dkim=pass header.d=shop.in; dmarc=pass)", r'"a\"; dkim=pass header.d=shop.in"@shop.in'):
        assert read(ours % trick + "\r\n") == ("invalid", "missing", "missing")


# --- DNS records --------------------------------------------------------------------------

@pytest.fixture
def dns(monkeypatch):
    records = {}
    monkeypatch.setattr(domaincheck, "_txt", lambda name: records.get(name, []))
    monkeypatch.setattr(domaincheck, "_zone", lambda domain: "shop.in")
    return records


def fix(check, host, states, address="billing@shop.in", **kw):
    return next((f for f in dns_fixes(address, host, {**PASS, **states}, **kw) if f["check"] == check), None)


@pytest.mark.parametrize("host,include", [
    ("smtp.gmail.com", "_spf.google.com"), ("smtppro.zoho.com", "zohomail.com"), ("smtp.hostinger.com", "_spf.mail.hostinger.com"),
    ("smtp.titan.email", "spf.titan.email"), ("smtpout.secureserver.net", "secureserver.net"), ("smtp.office365.com", "spf.protection.outlook.com")])
def test_exact_spf_record_for_each_provider(dns, host, include):
    record = fix("spf", host, {"spf": "missing"})["records"][0]
    assert record == {"type": "TXT", "name": "@", "full_name": "shop.in", "value": f"v=spf1 include:{include} ~all"}


def test_spf_keeps_what_the_domain_already_has(dns):
    assert spf_with(["v=spf1 a mx include:other.net -all"], "_spf.google.com") == "v=spf1 a mx include:other.net include:_spf.google.com -all"
    assert spf_with(["v=spf1 mx redirect=other.net"], "x.net") == "v=spf1 mx include:x.net redirect=other.net"
    assert spf_with(["v=spf1 mx"], "x.net") == "v=spf1 mx include:x.net ~all"
    dns["shop.in"] = ["google-site-verification=1", "v=spf1 mx ~all", "v=spf1 include:_spf.google.com -all"]
    both = fix("spf", "smtp.gmail.com", {"spf": "invalid"})
    assert both["records"][0]["value"] == "v=spf1 mx include:_spf.google.com ~all" and len(both["remove"]) == 2
    dns["shop.in"] = ["v=spf1 include:_spf.google.com ~all"]
    right = fix("spf", "smtp.gmail.com", {"spf": "invalid"})
    assert right["records"] == [] and "allows your provider" in right["text"]


def test_unknown_values_are_never_made_up(dns):
    for host in ("mail.small-host.example", "smtppro.zoho.in", "smtp.gmail.com.evil.example", "notgmail.com"):
        f = fix("spf", host, {"spf": "missing"})
        assert f["records"] == [] and f["text"]
    assert fix("dkim", "smtp.gmail.com", {"dkim": "missing"})["records"] == []
    assert "Ask your email provider" in fix("dkim", "mail.small-host.example", {"dkim": "missing"})["text"]


def test_dkim_and_dmarc_records(dns):
    names = [(r["type"], r["name"], r["value"]) for r in fix("dkim", "smtp.hostinger.com", {"dkim": "missing"})["records"]]
    assert names[0] == ("CNAME", "hostingermail-a._domainkey", "hostingermail-a.dkim.mail.hostinger.com") and len(names) == 3
    assert "gappssmtp.com" in fix("dkim", "smtp.gmail.com", {"dkim": "invalid"}, signed_by="x.gappssmtp.com")["text"]
    assert fix("dmarc", "h", {"dmarc": "missing"})["records"][0] == {
        "type": "TXT", "name": "_dmarc", "full_name": "_dmarc.shop.in", "value": "v=DMARC1; p=none"}
    assert fix("dmarc", "h", {"dmarc": "missing"}, address="a@mail.shop.in")["records"][0]["name"] == "_dmarc.mail"
    dns["_dmarc.shop.in"] = ["v=DMARC1; p=reject"]
    assert fix("dmarc", "h", {"dmarc": "invalid"}, address="a@mail.shop.in")["records"] == []


def test_before_the_first_result_only_certain_gaps_are_listed(dns, monkeypatch):
    unchecked = dict.fromkeys(PASS, "unchecked")
    assert [f["check"] for f in dns_fixes("a@shop.in", "smtp.gmail.com", unchecked)] == ["spf", "dmarc"]
    dns.update({"shop.in": ["v=spf1 include:_spf.google.com ~all"], "_dmarc.shop.in": ["v=DMARC1; p=none"]})
    assert dns_fixes("a@shop.in", "smtp.gmail.com", unchecked) == []
    monkeypatch.setattr(domaincheck, "_txt", lambda name: None)  # DNS is down
    assert dns_fixes("a@shop.in", "smtp.gmail.com", unchecked) == []


def test_free_addresses_get_no_dns_steps(dns):
    assert dns_fixes("me@gmail.com", "smtp.gmail.com", dict.fromkeys(PASS, "missing")) == []


# --- The check email, from start to finish ------------------------------------------------

class Box:
    """Stands in for the check inbox."""
    mail, broken = {}, False  # folder -> [(subject, headers)]

    def __init__(self, host, port):
        if Box.broken:
            raise OSError("down")

    def login(self, user, password): ...
    def logout(self): ...

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"']

    def select(self, folder, readonly):
        assert readonly
        self.rows = Box.mail.get(folder.strip('"'), [])
        return "OK", []

    def uid(self, command, *args):
        if command == "SEARCH":
            return "OK", [b" ".join(str(n).encode() for n, (subject, _) in enumerate(self.rows) if args[1].strip('"') in subject)]
        return "OK", [(b"1", self.rows[int(args[0])][1].encode()), b")"]


@pytest.fixture
def inbox(monkeypatch, dns):
    for k, v in {"check_inbox_email": "check@gmail.com", "check_inbox_imap_host": "imap.gmail.com", "check_inbox_auth_server": "mx.google.com"}.items():
        monkeypatch.setattr(settings(), k, v)
    Box.mail, Box.broken = {}, False
    monkeypatch.setattr(domaincheck, "PinnedIMAP", Box)
    return Box


def start(t, smtp, **values):
    account(t, **{**dict.fromkeys(PASS, "unchecked"), "from_email": "billing@shop.in", **values})
    row = t.http.post(f"/api/smtp/{t.account}/test").json()
    to, raw = smtp.messages[-1]
    assert to == "check@gmail.com" and b"From: " in raw
    return row


def deliver(t, headers, folder="INBOX"):
    Box.mail = {folder: [(f"Clivoy domain check {account(t).check_token}", headers)]}
    domaincheck.read_checks()


def test_check_email_lifts_the_limit(tenant, smtp, inbox):
    automatic(tenant)
    row = start(tenant, smtp)
    assert (row["spf"], row["today_limit"], row["verified"]) == ("waiting", 10, False)
    assert [f["check"] for f in row["dns_fixes"]] == ["spf", "dmarc"]
    assert tenant.sends() == [] and tenant.usage()["used"] == 0  # the check is never counted
    deliver(tenant, GMAIL)
    row = tenant.http.get("/api/smtp").json()[0]
    assert row["verified"] and row["dns_fixes"] == [] and row["today_limit"] == 50


def test_check_email_in_spam_is_found_and_explains_what_to_add(tenant, smtp, inbox):
    automatic(tenant)
    start(tenant, smtp, host="127.0.0.1")
    deliver(tenant, GMAIL.replace("dkim=pass", "dkim=none"), folder="[Gmail]/Spam")
    row = tenant.http.get("/api/smtp").json()[0]
    assert (row["spf"], row["dkim"], row["dmarc"]) == ("pass", "missing", "pass") and row["today_limit"] == 10
    assert [f["check"] for f in row["dns_fixes"]] == ["dkim"]


def test_check_problems_keep_old_results(tenant, smtp, inbox, admin):
    start(tenant, smtp, **PASS)
    assert tenant.http.get("/api/smtp").json()[0]["verified"]  # a new check does not lower the limit
    Box.broken = True
    domaincheck.read_checks()
    assert account(tenant).check_waiting
    account(tenant, check_sent_at=now() - timedelta(hours=1))
    domaincheck.read_checks()
    a = account(tenant)
    assert not a.check_waiting and a.check_problem == "not arrived" and pace.verified(a)
    assert admin.get("/api/admin/dashboard").json()["failed_checks"] == 1
    Box.broken = False
    start(tenant, smtp, **PASS)
    deliver(tenant, GMAIL.replace("mx.google.com;", "mx.wrong.example;"))
    assert account(tenant).check_problem == "no result" and pace.verified(account(tenant))
    start(tenant, smtp, **PASS)
    deliver(tenant, GMAIL.replace("spf=pass", "spf=temperror"))
    assert pace.verified(account(tenant))


def test_result_for_an_old_address_is_dropped(tenant, smtp, inbox):
    start(tenant, smtp)
    token = account(tenant).check_token
    row = tenant.http.get("/api/smtp").json()[0]
    change = {k: row[k] for k in ("label", "from_name", "host", "port", "security", "username", "daily_limit")}
    assert tenant.http.put(f"/api/smtp/{tenant.account}", json={**change, "from_email": "new@shop.in"}).status_code == 200
    domaincheck._save(tenant.account, token, {**PASS, "signed_by": ""})
    assert account(tenant).spf == "unchecked"


def test_changing_the_sender_starts_again_but_a_new_label_does_not(tenant):
    account(tenant, warm_step=3)
    row = tenant.http.get("/api/smtp").json()[0]
    change = {k: row[k] for k in ("label", "from_name", "from_email", "host", "port", "security", "username", "daily_limit")}
    tenant.http.put(f"/api/smtp/{tenant.account}", json={**change, "label": "Shop"})
    assert account(tenant).warm_step == 3 and pace.verified(account(tenant))
    tenant.http.put(f"/api/smtp/{tenant.account}", json={**change, "from_email": "x@new.in"})
    assert account(tenant).warm_step == 0 and not pace.verified(account(tenant))


def test_checks_repeat_daily_when_failing_and_weekly_when_passing(tenant, smtp, inbox):
    due = lambda **v: (account(tenant, check_waiting=False, next_send_at=None, **v), tenant.account in domaincheck.due_checks())[1]
    assert due(check_sent_at=None)  # after the update, every address is checked once
    assert not due(check_sent_at=now() - timedelta(days=2))
    assert due(check_sent_at=now() - timedelta(days=8))
    assert due(check_sent_at=now() - timedelta(days=2), dkim="missing")
    assert not due(check_sent_at=now() - timedelta(hours=2), dkim="missing")
    account(tenant, check_sent_at=None)
    domaincheck.recheck(tenant.account)
    domaincheck.recheck(tenant.account)
    assert len(smtp.messages) == 1 and account(tenant).check_waiting


def test_a_test_does_not_lift_the_providers_pause(tenant):
    account(tenant, paused_until=now() + timedelta(hours=5), pause_reason="daily limit")
    assert tenant.http.post(f"/api/smtp/{tenant.account}/test").json()["paused_until"]


def test_without_a_check_inbox_the_limit_stays_low(tenant, admin):
    automatic(tenant)
    account(tenant, **dict.fromkeys(PASS, "unchecked"))
    row = tenant.http.post(f"/api/smtp/{tenant.account}/test").json()
    assert row["status"] == "ok" and row["today_limit"] == 10 and row["check_problem"] == "no inbox"
    assert admin.get("/api/admin/dashboard").json()["check_inbox_ready"] is False


def test_production_cannot_turn_checks_off():
    good = dict(database_url="x", encryption_keys="x", environment="production", public_url="https://x.in",
                system_smtp_security="ssl", link_signing_key="x" * 40, allow_private_smtp=False)
    Settings(**good)
    with pytest.raises(ValueError, match="SENDER_CHECKS"):
        Settings(**good, sender_checks=False)


def test_another_business_sees_none_of_it(smtp):
    a, b = Tenant(port=smtp.port), Tenant(port=smtp.port)
    account(a, dns_fixes=[{"check": "spf", "text": "secret-a", "records": [], "remove": []}], spf="missing")
    assert "secret-a" in a.http.get("/api/smtp").text and "secret-a" not in b.http.get("/api/smtp").text
    assert b.http.post(f"/api/smtp/{a.account}/test").status_code == 404
    automatic(a), automatic(b)
    account(b, warm_step=4)
    assert (a.http.get("/api/dashboard").json()["daily_limit"], b.http.get("/api/dashboard").json()["daily_limit"]) == (10, 200)


# --- The daily limit grows ----------------------------------------------------------------

@pytest.fixture
def growing(tenant):
    automatic(tenant)
    account(tenant, imap_status="ok", imap_since=now() - timedelta(days=60), warm_since=now() - timedelta(days=20))
    return tenant


def history(t, days, each, bounced=0, first=2):
    """Accepted emails on past days, the newest `first` days ago."""
    queue(t, 1)
    with system_session() as s:
        one = s.scalars(select(Send).where(Send.business_id == t.id, Send.status == "queued")).one()
        one.status = "cancelled"
        batch = Batch(id=uuid4(), business_id=t.id, smtp_account_id=t.account, size=days * each)
        s.add(batch)
        s.flush()
        for n in range(days * each):
            s.add(Send(business_id=t.id, batch_id=batch.id, smtp_account_id=t.account, to_email=f"h{n}@example.org",
                       invoice_id=one.invoice_id, file_id=one.file_id,
                       message_id=uuid4().hex, status="accepted", claimed_at=now() - timedelta(days=first + n // each),
                       bounced_at=now() if n < bounced else None))
        s.commit()


def review(t):
    pace.review_limits()
    with system_session() as s:
        return pace.account_limit(s.get_one(Business, t.id), s.get_one(SmtpAccount, t.account))


def test_limit_rises_one_step_after_three_busy_days(growing):
    assert review(growing) == 50
    history(growing, 2, 25)
    assert review(growing) == 50
    history(growing, 1, 25, first=5)
    assert review(growing) == 75
    assert review(growing) == 75  # the same days never count twice
    with system_session() as s:
        assert s.scalar(select(Activity.detail).where(Activity.action == "Daily limit raised")).endswith("75 a day")


@pytest.mark.parametrize("bounced,expected", [(1, 150), (3, 100), (8, 75)])
def test_bounces_hold_or_lower_the_limit(growing, bounced, expected):
    account(growing, warm_step=2)  # 100 a day
    history(growing, 3, 50, bounced=bounced)  # 0.7%, 2% and 5.3%
    assert review(growing) == expected


def test_quiet_or_recent_days_do_not_count(growing):
    history(growing, 5, 24)
    assert review(growing) == 50
    history(growing, 1, 60, first=0)  # today: bounces may still come
    assert review(growing) == 50


def test_limit_waits_for_the_bounce_inbox(growing):
    history(growing, 3, 30)
    account(growing, imap_status="off")
    assert review(growing) == 50 and growing.http.get("/api/smtp").json()[0]["needs_bounce_inbox"]
    account(growing, imap_status="ok", imap_since=now())  # bounces before today were never seen
    assert review(growing) == 50
    account(growing, imap_since=now() - timedelta(days=60))
    assert review(growing) == 75


def test_limit_stops_at_the_top_the_provider_and_free_addresses(growing):
    history(growing, 4, 50)
    account(growing, daily_limit=50)
    assert review(growing) == 50 and account(growing).warm_step == 0
    account(growing, daily_limit=10000, from_email="shop@gmail.com", warm_step=2)
    assert review(growing) == 100 and account(growing).warm_step == 2
    account(growing, warm_step=99)
    assert review(growing) == 100
    account(growing, from_email="a@shop.in")
    assert review(growing) == 500


def test_many_new_addresses_share_one_limit(growing, smtp):
    with system_session() as s:
        first = s.get_one(SmtpAccount, growing.account)
        other = SmtpAccount(id=uuid4(), business_id=growing.id, label="Two", from_name="x", from_email="x@two.in", host="127.0.0.1", port=smtp.port,
                            security="none", username="u", password_enc=first.password_enc, daily_limit=1000, status="ok", **PASS)
        s.add(other)
        s.commit()
        other_id = other.id
    queue(growing, 30)
    sender.run_account(growing.account)
    growing.account, first_id = other_id, growing.account
    queue(growing, 30)
    sender.run_account(other_id)
    growing.account = first_id
    assert len(smtp.messages) == 50


def test_admin_number_replaces_the_steps(growing, admin):
    url = f"/api/admin/customers/{growing.id}"
    assert (admin.get(url).json()["daily_limit"], admin.get(url).json()["fixed_limit"]) == (50, None)
    admin.put(url, json={"daily_limit": 300})
    history(growing, 3, 50)
    assert review(growing) == 300 and account(growing).warm_step == 0
    assert (admin.get(url).json()["daily_limit"], admin.get(url).json()["fixed_limit"]) == (300, 300)
    account(growing, dmarc="missing")
    assert review(growing) == 300  # the admin decided, so the 10 a day rule is off too
    row = growing.http.get("/api/smtp").json()[0]
    assert row["today_limit"] == 300 and row["fixed_limit"] and not row["verified"]
    account(growing, dmarc="pass")
    admin.put(url, json={"status": "active"})  # other changes leave it alone
    assert admin.get(url).json()["fixed_limit"] == 300
    admin.put(url, json={"daily_limit": None})
    assert admin.get(url).json()["fixed_limit"] is None
    assert admin.get("/api/admin/customers").json()["rows"][0]["daily_limit"] == 50
    assert admin.get("/api/admin/sending-health").json()["businesses"][0]["daily_limit"] == 50


def test_late_bounce_is_seen_by_the_review(growing, smtp):
    account(growing, warm_step=1)
    queue(growing, 25)
    sender.run_account(growing.account)
    for x in growing.sends()[:2]:
        apply(growing.id, Bounce(x.id, "hard", ""))
    assert review(growing) == 50  # 8% bounced
