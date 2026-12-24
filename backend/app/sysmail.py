"""DakFlow's own messages: password links, new applications, usage warnings."""
import smtplib
import ssl
from email.message import EmailMessage

from .config import settings


def deliver(to: str, subject: str, body: str) -> None:
    c = settings()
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
