"""Clivoy's own messages: password links, new applications, usage warnings."""
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings


def explain(e: Exception) -> str:
    """Why an email could not be sent, for the admin."""
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return f"The server refused the username or password. Gmail and some others need an app password. Server said: {_text(e.smtp_error)}"
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return f"The server refused the address. Server said: {'; '.join(_text(raw) for _, raw in e.recipients.values())}"
    if isinstance(e, smtplib.SMTPResponseException):
        return f"Server said: {e.smtp_code} {_text(e.smtp_error)}"
    return f"Check the server name, port and security. ({_text(e)})"


def _text(raw) -> str:
    return (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))[:300]


def deliver(to: str, subject: str, body: str, c: Settings) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = c.system_from_email, to, " ".join(subject.split())
    m.set_content(body)
    if c.system_smtp_security == "ssl":
        server = smtplib.SMTP_SSL(c.system_smtp_host, c.system_smtp_port, timeout=25, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(c.system_smtp_host, c.system_smtp_port, timeout=25)
    with server:
        if c.system_smtp_security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if c.system_smtp_username:
            server.login(c.system_smtp_username, c.system_smtp_password)
        server.send_message(m)
