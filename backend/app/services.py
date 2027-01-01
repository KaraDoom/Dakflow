"""Clivoy's own email, the booking CAPTCHA and the check inbox. The admin can set them up in the admin panel.

A group that is saved there replaces its lines in .env. Everything is stored encrypted, and passwords
and secret keys never leave the server again.
"""
import imaplib
import json
import smtplib

from sqlalchemy import select

from . import captcha, outside, sysmail
from .config import Settings, settings
from .db import system_session
from .errors import Problem
from .models import ServiceSettings
from .net import IMAP_PORTS, SMTP_PORTS, PinnedIMAP
from .providers import inbox_problem
from .security import decrypt, encrypt
from .timeutil import now

GROUPS = {
    "email": ("system_smtp_host", "system_smtp_port", "system_smtp_security", "system_smtp_username", "system_smtp_password",
              "system_from_email", "admin_notify_email"),
    "booking": ("turnstile_site_key", "turnstile_secret_key"),
    "inbox": ("check_inbox_email", "check_inbox_password", "check_inbox_imap_host", "check_inbox_imap_port",
              "check_inbox_username", "check_inbox_auth_server"),
    **{p: (f"{p}_client_id", f"{p}_client_secret") for p in outside.PROVIDERS},
}
SECRETS = {"email": "system_smtp_password", "booking": "turnstile_secret_key", "inbox": "check_inbox_password",
           **{p: f"{p}_client_secret" for p in outside.PROVIDERS}}
# A saved secret may only go to the place it was typed for, so it is asked again when one of these changes.
TIED = {"email": ("system_smtp_host", "system_smtp_port", "system_smtp_username"), "booking": ("turnstile_site_key",),
        "inbox": ("check_inbox_imap_host", "check_inbox_imap_port", "check_inbox_username", "check_inbox_email"),
        **{p: (f"{p}_client_id",) for p in outside.PROVIDERS}}


def _saved(s, lock=False) -> tuple[ServiceSettings | None, dict]:
    query = select(ServiceSettings).where(ServiceSettings.id == 1)
    row = s.scalar(query.with_for_update() if lock else query)
    return row, json.loads(decrypt(row.values_enc)) if row and row.values_enc else {}


def live() -> Settings:
    """The settings as they are now: .env, and over it what the admin saved."""
    with system_session() as s:
        saved = _saved(s)[1]
    return settings().model_copy(update={k: v for group in saved.values() for k, v in group.items()})


def overview() -> dict:
    """For the admin panel. Says whether a secret is saved, never what it is."""
    with system_session() as s:
        row, saved = _saved(s)
    c = live()
    ready = {"email": bool(c.system_smtp_host and c.system_from_email), "booking": bool(c.turnstile_site_key and c.turnstile_secret_key),
             "inbox": c.check_inbox_ready, **{p: all(outside.keys(c, p)) for p in outside.PROVIDERS}}
    return {"mail_problem": row.mail_problem if row else "", "mail_problem_at": row.mail_problem_at if row else None,
            "addresses": {p: outside.redirect_url(p) for p in outside.PROVIDERS},
            "test_copy": settings().allow_private_smtp,
            "groups": {g: {"values": {k: getattr(c, k) for k in keys if k != SECRETS[g]}, "has_secret": bool(getattr(c, SECRETS[g])),
                           "ready": ready[g], "from_panel": g in saved} for g, keys in GROUPS.items()}}


def _try(group: str, c: Settings) -> None:
    """Use the new values once. Values that do not work are never saved."""
    local = settings().allow_private_smtp
    if group == "email":
        if not local and c.system_smtp_port not in SMTP_PORTS:
            raise Problem("Use port 465, 587 or 2525.", field="system_smtp_port")
        if not local and c.system_smtp_security == "none":
            raise Problem("Choose SSL or STARTTLS.", field="system_smtp_security")
        try:
            sysmail.deliver(c.admin_notify_email, "Clivoy can send email",
                            "This is a test from your Clivoy admin panel. You do not need to do anything.\n", c)
        except (OSError, smtplib.SMTPException) as e:
            raise Problem(f"Not saved, because the test email could not be sent. {sysmail.explain(e, c.system_smtp_host)}")
    elif group == "booking":
        try:
            errors = captcha.ask(c.turnstile_secret_key, "a-test-from-the-admin-panel", "").get("error-codes", [])
        except (OSError, ValueError):
            raise Problem("Not saved, because Cloudflare could not be reached. Try again in a minute.", 503)
        if "invalid-input-secret" in errors or "missing-input-secret" in errors:
            raise Problem("Cloudflare does not know this secret key. Copy it again.", field="turnstile_secret_key")
    elif group in outside.PROVIDERS:
        outside.check_keys(c, group)
    else:
        if not local and c.check_inbox_imap_port not in IMAP_PORTS:
            raise Problem("Use port 993.", field="check_inbox_imap_port")
        try:
            box = PinnedIMAP(c.check_inbox_imap_host, c.check_inbox_imap_port)
            try:
                box.login(c.check_inbox_username or c.check_inbox_email, c.check_inbox_password)
            finally:
                box.logout()
        except (OSError, imaplib.IMAP4.error) as e:
            raise Problem(f"Not saved, because the inbox could not be opened. {inbox_problem(c.check_inbox_imap_host, e)}")


def save(s, group: str, values: dict) -> None:
    secret, old = SECRETS[group], live()
    if not values[secret]:
        if getattr(old, secret) and any(values[k] != getattr(old, k) for k in TIED[group]):
            raise Problem("Enter this again, because something above changed.", field=secret)
        values = {**values, secret: getattr(old, secret)}
    if not values[secret] and (group != "email" or values["system_smtp_username"]):
        raise Problem("Enter this too.", field=secret)
    _try(group, old.model_copy(update=values))
    if not s.get(ServiceSettings, 1):
        s.merge(ServiceSettings(id=1))
        s.flush()
    row, saved = _saved(s, lock=True)
    row.values_enc = encrypt(json.dumps({**saved, group: values}))
    if group == "email":
        row.mail_problem, row.mail_problem_at = "", None


def forget(s, group: str) -> None:
    """Use the lines in .env again."""
    row, saved = _saved(s, lock=True)
    if row:
        saved.pop(group, None)
        row.values_enc = encrypt(json.dumps(saved))


def send_own(to: str, subject: str, body: str, headers: dict | None = None) -> None:
    """Send one of Clivoy's own emails, and remember a failure so that the admin panel can show it."""
    try:
        sysmail.deliver(to, subject, body, live(), headers)
    except smtplib.SMTPRecipientsRefused:
        raise  # a problem with that one address, not with the set-up
    except (OSError, smtplib.SMTPException) as e:
        _note(sysmail.explain(e, live().system_smtp_host))
        raise
    _note("")


def _note(problem: str) -> None:
    with system_session() as s:
        row = s.get(ServiceSettings, 1)
        if (row.mail_problem if row else "") == problem:
            return
        s.merge(ServiceSettings(id=1, mail_problem=problem, mail_problem_at=now() if problem else None))
        s.commit()
