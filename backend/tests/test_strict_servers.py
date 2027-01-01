"""What leaves must be accepted by a mail server that follows the rules to the letter."""
import random
import re
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr
from html import unescape
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import update

from app.bounces import Bounce, apply
from app.db import system_session
from app.mime import MAIL
from app.models import Business, SmtpAccount
from app.sender import run_account
from conftest import Tenant


def _check(raw: bytes):
    raw.decode("ascii")  # nothing else may be sent without 8BITMIME
    assert b"\n" not in raw.replace(b"\r\n", b"") and max(map(len, raw.split(b"\r\n"))) <= 998
    link = re.search(rb"^List-Unsubscribe: (.*)\r\n", raw, re.M)
    if link:
        assert re.fullmatch(rb"<https?://[^<>\s]+>", link[1])
    m = message_from_bytes(raw, policy=policy.default)
    assert not [d for p in m.walk() for d in p.defects]
    # What the filters of hosting companies refuse: see Namecheap's list of "Jellyfish" error codes.
    links = {}
    for p in m.walk():
        assert p is m or "MIME-Version" not in p
        if p.is_multipart() or p.get_content_maintype() != "text" and p.get_content_subtype() != "ics":
            continue
        data = p.get_payload(decode=True)
        assert p.get("Content-Transfer-Encoding") != "base64" or not data.isascii()
        links[p.get_content_type()] = sorted(re.findall(r"https?://[^\s\"<>]+", data.decode()))
        if p.get_content_subtype() == "html":
            links["text/html"] = sorted(map(unescape, links["text/html"]))
        if p.get_filename():
            assert p.get_param("name") == p.get_filename()
    assert links["text/plain"] == links["text/html"]
    return m


def test_subjects_and_names_with_accents_keep_every_character():
    rnd, letters = random.Random(7), "abc éàñß  म日😀,.\"<>()"
    for n in range(1500):
        text = " ".join("".join(rnd.choice(letters) for _ in range(rnd.randint(1, 120))).split()) or "é"
        m = EmailMessage(policy=MAIL)
        m["Subject"], m["From"], m["To"] = text, formataddr((text, "me@example.org")), "you@example.org"
        m.set_content("Hi")
        raw = m.as_bytes(policy=MAIL)
        raw.decode("ascii")
        assert max(map(len, raw.split(b"\r\n"))) <= 78, raw
        # Read with the older decoder: the new one in Python 3.12.3 adds spaces to names of its own.
        back = message_from_bytes(raw, policy=policy.compat32)
        read = lambda value: str(make_header(decode_header(value)))
        assert read(back["Subject"]) == text
        if not text.isascii():
            name, address = back["From"].rsplit("<", 1)
            assert (read(name.strip()), address) == (text, "me@example.org>")


def test_all_emails_with_accents_are_plain_ascii(tenant, smtp):
    with system_session() as s:
        s.execute(update(Business).where(Business.id == tenant.id).values(name="Café Zoë", address="Straße 1"))
        s.commit()
    start = (datetime.now(ZoneInfo("UTC")) + timedelta(days=4)).replace(microsecond=0).isoformat()
    service = tenant.http.post("/api/services", json={"name": "Dégustation à la carte, avec un nom très long pour voir", "minutes": 30}).json()["id"]
    r = tenant.http.post("/api/appointments", json={"key": uuid4().hex, "service_id": service, "start": start, "smtp_account_id": str(tenant.account),
                                                    "client_name": "Ravi", "client_email": "c@example.org"})
    assert r.status_code == 200, r.text
    tenant.send(tenant.invoice(to="ravi@example.org"))
    r = tenant.http.post("/api/mailings", json={"key": uuid4().hex, "smtp_account_id": str(tenant.account), "subject": "Fermé lundi, à bientôt " * 4,
                                                "message": "À mardi. " + "é" * 1500, "emails": "y@example.org"})
    assert r.status_code == 200, r.text
    run_account(tenant.account)
    seen = [_check(x[1]) for x in smtp.messages]
    assert len(seen) == 3
    assert ("Fermé lundi, à bientôt " * 4).strip() in [m["Subject"] for m in seen]
    ics = [p.get_content() for m in seen for p in m.walk() if p.get_content_type() == "text/calendar"]
    assert "Dégustation" in ics[0].replace("\r\n ", "").replace("\n ", "")


def test_every_email_about_a_meeting_or_event_keeps_the_rules(tenant, smtp):
    http, key = tenant.http, lambda: uuid4().hex
    soon = lambda days: (datetime.now(ZoneInfo("UTC")) + timedelta(days=days)).replace(microsecond=0).isoformat()
    service = http.post("/api/services", json={"name": "Café", "minutes": 30, "ways": [{"kind": "video", "link": "https://meet.example.com/a?b=1&c=2"}]}).json()["id"]
    a = http.post("/api/appointments", json={"key": key(), "service_id": service, "start": soon(4), "smtp_account_id": str(tenant.account),
                                             "client_name": "R", "client_email": "c@example.org", "guests": [{"email": "g@example.org"}]}).json()["id"]
    i = http.post("/api/invitations", json={"key": key(), "invitation": {"title": "Fête", "starts_at": soon(9), "ends_at": soon(10), "mode": "both", "place": "Pune",
                                                                         "link": "https://meet.example.com/party", "reply_by": soon(8)}}).json()["id"]
    assert http.post(f"/api/invitations/{i}/send", json={"key": key(), "smtp_account_id": str(tenant.account), "emails": "e@example.org"}).status_code == 200
    run_account(tenant.account)
    assert http.post(f"/api/appointments/{a}/move", json={"start": soon(5), "message": "Désolé"}).status_code == 200
    assert http.post(f"/api/invitations/{i}/news", json={"key": key(), "smtp_account_id": str(tenant.account), "message": "New hall"}).status_code == 200
    run_account(tenant.account)
    assert http.post(f"/api/appointments/{a}/cancel", json={}).status_code == 200
    assert http.post(f"/api/invitations/{i}/cancel", json={"key": key(), "smtp_account_id": str(tenant.account)}).status_code == 200
    run_account(tenant.account)
    seen = [_check(x[1]) for x in smtp.messages]
    assert len(seen) == 9
    page = next(m for m in seen if m["Subject"].startswith("Your appointment with") and "is confirmed" in m["Subject"]).get_body(("html",)).get_content()
    assert '<a href="https://meet.example.com/a?b=1&amp;c=2"' in page


def test_appointment_is_a_correct_meeting_request(tenant, smtp):
    """RFC 5546 and 6047: a request, its new time and its cancellation belong together."""
    start = (datetime.now(ZoneInfo("UTC")) + timedelta(days=4)).replace(microsecond=0)
    service = tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30}).json()["id"]
    id = tenant.http.post("/api/appointments", json={"key": uuid4().hex, "service_id": service, "start": start.isoformat(), "smtp_account_id": str(tenant.account),
                                                     "client_name": "Visitor text", "client_email": "c@example.org"}).json()["id"]
    run_account(tenant.account)
    assert tenant.http.post(f"/api/appointments/{id}/move", json={"start": (start + timedelta(days=1)).isoformat()}).status_code == 200
    run_account(tenant.account)
    assert tenant.http.post(f"/api/appointments/{id}/cancel").status_code == 200
    run_account(tenant.account)
    uids, numbers = set(), []
    for raw, method in zip([x[1] for x in smtp.messages], ("REQUEST", "REQUEST", "CANCEL"), strict=True):
        m = _check(raw)
        inline, attached = [p for p in m.walk() if p.get_content_type() == "text/calendar"]
        assert attached.get_filename() == "invite.ics" and attached.get_param("method") == method
        assert inline.get_param("method") == method and inline.get_content_charset() == "utf-8"
        text = inline.get_payload(decode=True).decode()
        assert b"Visitor text" not in raw and text == attached.get_payload(decode=True).decode() and "Visitor" not in text and "http" not in text
        assert all(len(x.encode()) <= 75 for x in text.split("\r\n"))
        rows = text.replace("\r\n ", "").split("\r\n")
        for once in ("BEGIN:VEVENT", "UID:", "DTSTAMP:", "DTSTART:", "DTEND:", "SUMMARY:", "ORGANIZER;", "ATTENDEE;", "SEQUENCE:", "STATUS:"):
            assert len([x for x in rows if x.startswith(once)]) == 1, once
        assert f"METHOD:{method}" in rows and f"STATUS:{'CANCELLED' if method == 'CANCEL' else 'CONFIRMED'}" in rows
        assert next(x for x in rows if x.startswith("ORGANIZER")).endswith("mailto:" + m["From"].addresses[0].addr_spec)
        assert next(x for x in rows if x.startswith("ATTENDEE")).endswith("mailto:c@example.org")
        uids.add(next(x for x in rows if x.startswith("UID:")))
        numbers.append(int(next(x for x in rows if x.startswith("SEQUENCE:"))[9:]))
    assert len(uids) == 1 and numbers == [0, 1, 2]


def test_an_address_is_not_used_as_the_sender_name(tenant, smtp):
    with system_session() as s:
        s.execute(update(SmtpAccount).where(SmtpAccount.id == tenant.account).values(from_name="me@example.org"))
        s.execute(update(Business).where(Business.id == tenant.id).values(name="Asha Studio"))
        s.commit()
    tenant.send(tenant.invoice(to="ravi@example.org"))
    run_account(tenant.account)
    assert _check(smtp.messages[0][1])["From"].addresses[0].display_name == "Asha Studio"


def test_confirmation_and_bulk_email_can_go_again_after_a_bounce(tenant, smtp):
    start = (datetime.now(ZoneInfo("UTC")) + timedelta(days=4)).replace(microsecond=0).isoformat()
    service = tenant.http.post("/api/services", json={"name": "Haircut", "minutes": 30}).json()["id"]
    id = tenant.http.post("/api/appointments", json={"key": uuid4().hex, "service_id": service, "start": start, "smtp_account_id": str(tenant.account),
                                                     "client_name": "Ravi", "client_email": "c@example.org"}).json()["id"]
    again = lambda: tenant.http.post(f"/api/appointments/{id}/confirmation").status_code
    assert again() == 409  # the first one still waits
    run_account(tenant.account)
    first = next(x for x in tenant.sends() if x.kind == "booking")
    apply(tenant.id, Bounce(first.id, "hard", "5.1.1"))
    assert again() == 409
    assert tenant.http.post("/api/blocked/remove", json={"email": "c@example.org"}).status_code == 200
    other = Tenant("Other", port=smtp.port)
    assert other.http.post(f"/api/appointments/{id}/confirmation").status_code == 404
    assert again() == 200
    run_account(tenant.account)
    assert len(smtp.messages) == 2

    body = {"key": uuid4().hex, "smtp_account_id": str(tenant.account), "emails": "y@example.org"}
    letter = tenant.http.post("/api/mailings", json=body | {"subject": "Closed", "message": "See you."}).json()["id"]
    run_account(tenant.account)
    more = lambda: tenant.http.post(f"/api/mailings/{letter}/send", json=body | {"key": uuid4().hex}).status_code
    assert more() == 409  # accepted, so nobody gets it twice
    apply(tenant.id, Bounce(next(x.id for x in tenant.sends() if x.kind == "mailing"), "soft", "5.0.0"))
    assert more() == 200
