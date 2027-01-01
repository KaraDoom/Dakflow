"""Bulk sending: one email to many people, and the switches for it."""
from email import message_from_bytes, policy
from uuid import uuid4

from app.db import system_session
from app.models import Business
from app.sender import run_account
from conftest import Tenant


def write(t, emails, subject="Closed on Monday", body="We are back on Tuesday.\nSee you then.", key=None, **more):
    return t.http.post("/api/mailings", json={"key": key or uuid4().hex, "smtp_account_id": str(t.account), "subject": subject,
                                              "message": body, "emails": emails, **more})


def text_of(raw, kind="plain"):
    m = message_from_bytes(raw, policy=policy.default)
    return m, m.get_body((kind,)).get_content()


def test_one_email_each_and_nobody_sees_the_others(tenant, smtp):
    key = uuid4().hex
    first = write(tenant, "a@example.org, B@example.org\na@example.org", key=key)
    assert first.json()["queued"] == 2 and write(tenant, "a@example.org, B@example.org", key=key).json() == first.json()
    run_account(tenant.account)
    assert sorted(to for to, _ in smtp.messages) == ["a@example.org", "b@example.org"] and tenant.usage()["used"] == 2
    for to, raw in smtp.messages:
        m, text = text_of(raw)
        assert m["To"] == to and m["Subject"] == "Closed on Monday" and "one-click" in m["List-Unsubscribe-Post"].lower()
        assert "We are back on Tuesday.\nSee you then." in text.replace("\r", "") and "/opt-out/" in text and "Pune" in text
        assert text_of(raw, "html")[1].count("<a ") == 1  # only the link to stop emails
    d = tenant.http.get(f"/api/mailings/{first.json()['id']}").json()
    assert d["counts"] == {"waiting": 0, "accepted": 2, "failed": 0, "bounced": 0} and len(d["sends"]) == 2
    row = tenant.http.get("/api/emails").json()["rows"][0]
    assert (row["kind"], row["about"], row["about_id"]) == ("mailing", "Closed on Monday", first.json()["id"])


def test_more_people_later_but_nobody_twice_and_no_opted_out(tenant, smtp):
    id = write(tenant, "a@example.org").json()["id"]
    run_account(tenant.account)
    token = text_of(smtp.messages[0][1])[1].split("/opt-out/")[1].split()[0]
    assert tenant.http.post(f"/api/public/opt-out/{token}").status_code == 200
    more = lambda emails: tenant.http.post(f"/api/mailings/{id}/send", json={"key": uuid4().hex, "smtp_account_id": str(tenant.account), "emails": emails})
    assert more("a@example.org c@example.org").json() == {"queued": 1, "already": 1, "blocked": 0}
    assert more("a@example.org c@example.org").status_code == 409
    other = write(tenant, "a@example.org d@example.org", subject="Another").json()
    assert (other["queued"], other["blocked"]) == (1, 1)  # opting out counts for every later email


def test_what_cannot_be_sent(tenant, smtp):
    for emails, field in (("", "emails"), ("a@example.org nonsense", "emails"), (" ".join(f"a{n}@example.org" for n in range(501)), "emails")):
        assert write(tenant, emails).json()["field"] == field
    assert write(tenant, "a@example.org", subject=" ").json()["field"] == "subject"
    assert write(tenant, "a@example.org", body="").json()["field"] == "message"
    small = Tenant(emails=2, port=smtp.port)
    assert write(small, "a@example.org b@example.org c@example.org").status_code == 409
    assert small.http.get("/api/mailings").json()["rows"] == [] and small.usage()["held"] == 0  # nothing is half saved


def test_the_text_cannot_become_html_or_headers(tenant, smtp):
    write(tenant, "a@example.org", subject="Hi\r\nBcc: x@example.org", body="<script>alert(1)</script>")
    run_account(tenant.account)
    m, html = text_of(smtp.messages[0][1], "html")
    assert m["Bcc"] is None and m["Subject"] == "Hi Bcc: x@example.org" and "<script>" not in html and len(smtp.messages) == 1


def test_bulk_emails_go_last(tenant, smtp):
    write(tenant, "a@example.org b@example.org")
    tenant.send(tenant.invoice(to="client@example.org"))
    run_account(tenant.account)
    assert smtp.messages[0][0] == "client@example.org" and len(smtp.messages) == 3


def test_admin_turns_bulk_sending_off_and_on(tenant, admin):
    url = f"/api/admin/customers/{tenant.id}"
    switch = lambda **on: admin.put(url, json={"features": on})
    draft, second = tenant.invoice(), tenant.invoice()
    event = tenant.http.post("/api/invitations", json={"key": uuid4().hex, "invitation": {
        "title": "Opening", "starts_at": "2099-01-01T10:00:00Z", "place": "Pune"}}).json()["id"]
    invite = lambda emails: tenant.http.post(f"/api/invitations/{event}/send", json={"key": uuid4().hex, "smtp_account_id": str(tenant.account), "emails": emails})
    assert set(admin.get(url).json()["features"]) == {"proposals", "invoices", "appointments", "booking", "invitations", "bulk"}
    switch(bulk=False)
    assert write(tenant, "a@example.org").status_code == 403 and tenant.send(draft, second).status_code == 403
    assert invite("a@example.org b@example.org").status_code == 403
    for path in ("/api/csv/preview", "/api/appointments/csv/preview"):
        assert tenant.http.post(path, json={"content": "x", "mapping": {}}).status_code == 403
    assert invite("a@example.org").status_code == 200 and tenant.send(draft).status_code == 200  # one at a time still works
    assert tenant.http.get("/api/mailings").status_code == 200
    switch(bulk=True)
    assert write(tenant, "a@example.org b@example.org").status_code == 200


def test_admin_turns_online_booking_off(tenant, admin):
    tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30})
    on = lambda: tenant.http.put("/api/calendar", json={"enabled": True, "smtp_account_id": str(tenant.account)}).status_code
    assert on() == 200
    token = tenant.http.get("/api/calendar").json()["url"].split("/book/")[1]
    admin.put(f"/api/admin/customers/{tenant.id}", json={"features": {"booking": False}})
    assert tenant.http.get(f"/api/public/booking/{token}").json()["open"] is False and on() == 409
    d = tenant.http.get("/api/calendar").json()
    assert d["captcha_ready"] is False and tenant.http.put("/api/calendar", json={"hours": d["hours"]}).status_code == 200
    with system_session() as s:
        assert s.get_one(Business, tenant.id).features_off == ["booking"]
    assert "booking_off" in admin.get(f"/api/admin/customers/{tenant.id}").json()["booking"]["missing"]
