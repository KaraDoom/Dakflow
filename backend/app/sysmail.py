"""Clivoy's own messages: password links, new applications, usage warnings."""
import smtplib
import ssl
from contextlib import suppress
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from .config import Settings
from .mime import MAIL
from .providers import refused
from .timeutil import now


def explain(e: Exception, host: str) -> str:
    """Why an email could not be sent, for the admin."""
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return refused(host, e.smtp_error)
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return f"The server refused the address. Server said: {'; '.join(_text(raw) for _, raw in e.recipients.values())}"
    if isinstance(e, smtplib.SMTPResponseException):
        return f"Server said: {e.smtp_code} {_text(e.smtp_error)}"
    if isinstance(e, Unclear):
        return str(e)
    return f"Check the server name, port and security. ({_text(e)})"


def _text(raw) -> str:
    return (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))[:300]


class Unclear(OSError):
    """The connection broke while the email was on its way, so it may or may not have arrived."""


def deliver(to: str, subject: str, body: str, c: Settings, headers: dict | None = None) -> None:
    m = EmailMessage(policy=MAIL)
    m["From"], m["To"], m["Subject"] = c.system_from_email, to, " ".join(subject.split())
    m["Date"], m["Message-ID"] = format_datetime(now()), make_msgid(domain=c.system_from_email.rsplit("@", 1)[-1])
    for name, value in (headers or {}).items():
        m[name] = value
    m.set_content(body)
    if c.system_smtp_security == "ssl":
        server = smtplib.SMTP_SSL(c.system_smtp_host, c.system_smtp_port, timeout=25, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(c.system_smtp_host, c.system_smtp_port, timeout=25)
    try:
        if c.system_smtp_security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if c.system_smtp_username:
            server.login(c.system_smtp_username, c.system_smtp_password)
        try:
            server.send_message(m)
        except smtplib.SMTPNotSupportedError as e:  # letters in the address that this server cannot handle
            raise smtplib.SMTPRecipientsRefused({to: (553, str(e))}) from e
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused):
            raise  # a clear no
        except OSError as e:
            raise Unclear(f"The connection broke before the server answered. The email may have arrived. ({_text(e)})") from e
    finally:
        # The answer to the email is known by now. A problem while saying goodbye must not hide it.
        with suppress(OSError):
            server.quit()
        server.close()
