"""The help for an email account fits its own provider, and no raw Python text is shown."""
import imaplib

from app import bounces, providers
from app.db import system_session
from app.models import SmtpAccount


def test_help_fits_the_provider():
    other = providers.refused("mail.shop.example", b"Incorrect authentication data")
    assert "Server said: Incorrect authentication data." in other and "webmail" in other
    assert "Google" not in other and "app password" not in other
    assert "Google needs a 16-character app password" in providers.refused("smtp.gmail.com", b"no")
    assert "Zoho" in providers.login_help("smtp.zoho.in") and "application password" in providers.login_help("mail.privateemail.com")


def test_sending_services_are_known():
    for host, id in {"smtp-relay.brevo.com": "brevo", "smtp.sendgrid.net": "sendgrid", "email-smtp.ap-south-1.amazonaws.com": "ses",
                     "smtp.eu.mailgun.org": "mailgun", "smtp.gmail.com": "gmail", "smtp.zoho.in": "zoho-in", "smtp.anything.example": "other", "": "other"}.items():
        assert providers.choice_for(host)["id"] == id, host


def test_inbox_problem_is_plain_text(tenant, monkeypatch):
    def refuse(account):
        raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Authentication failed.")
    monkeypatch.setattr(bounces, "open_inbox", refuse)
    with system_session() as s:
        a = s.get_one(SmtpAccount, tenant.account)
        a.imap_host, a.imap_username = "mail.shop.example", "me@shop.example"
        s.commit()
    detail = tenant.http.post(f"/api/smtp/{tenant.account}/test").json()["imap_detail"]
    assert detail.startswith("The server refused the username or password.") and "b'" not in detail and "Google" not in detail
    assert "Could not connect" in providers.inbox_problem("x.example", TimeoutError("timed out"))


def test_every_choice_is_offered_with_safe_settings(tenant):
    rows = tenant.http.get("/api/smtp/providers").json()
    assert {"brevo", "sendgrid", "gmail", "microsoft", "zoho", "namecheap", "cpanel", "other"} <= {r["id"] for r in rows}
    assert all((r["port"], r["security"]) in ((465, "ssl"), (587, "starttls")) and r["imap_port"] == 993 and r["help"] for r in rows)
