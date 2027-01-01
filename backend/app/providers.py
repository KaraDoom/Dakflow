"""What we know about email providers: their SPF part, and where they show the DKIM record.

Every value was read on the provider's own help page on 2026-12-31. A provider is added only when
its page states the value; for the rest, the customer is told what to ask for.
"""
import imaplib
import re
from dataclasses import dataclass, field

FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.in", "yahoo.co.in", "ymail.com", "rocketmail.com", "aol.com",
    "outlook.com", "outlook.in", "hotmail.com", "hotmail.co.in", "live.com", "live.in", "msn.com", "rediffmail.com",
    "icloud.com", "me.com", "mac.com", "zohomail.com", "zohomail.in", "proton.me", "protonmail.com", "gmx.com", "mail.com",
}


@dataclass(frozen=True)
class Provider:
    name: str
    hosts: tuple[str, ...]
    spf: str | None  # the domain in “include:”
    dkim: str  # where the customer finds the record
    dkim_records: tuple[tuple[str, str], ...] = field(default=())  # only if they are the same for every domain
    spf_help: str = ""


PROVIDERS = (
    Provider("Google Workspace", ("gmail.com", "googlemail.com"), "_spf.google.com",
             "In the Google Admin console, open Apps, Google Workspace, Gmail, then Authenticate email. Generate the record, "
             "add it to your DNS, then come back and press Start authentication."),
    Provider("Zoho Mail", ("zoho.com",), "zohomail.com",
             "In the Zoho Mail Admin Console, open Domains, choose your domain, then Email Configuration, DKIM. Press Add and copy the record."),
    # Zoho's help page gives no value for its Indian data centre.
    Provider("Zoho Mail", ("zoho.in",), None,
             "In the Zoho Mail Admin Console, open Domains, choose your domain, then Email Configuration, DKIM. Press Add and copy the record.",
             spf_help="In the Zoho Mail Admin Console, open Domains, choose your domain, then Email Configuration, SPF. Copy the record shown there."),
    Provider("Hostinger", ("hostinger.com",), "_spf.mail.hostinger.com", "Add these three records.",
             tuple((f"hostingermail-{x}._domainkey", f"hostingermail-{x}.dkim.mail.hostinger.com") for x in "abc")),
    Provider("Titan", ("titan.email",), "spf.titan.email",
             "In the Titan control panel, open Email Reputation. Under Add DKIM record, press Add and copy the record."),
    Provider("GoDaddy", ("secureserver.net",), "secureserver.net",
             "In GoDaddy, open the Email & Office Dashboard, then Manage, Set mail destination. Copy the two DKIM records shown there."),
    Provider("Microsoft 365", ("office365.com", "outlook.com"), "spf.protection.outlook.com",
             "In the Microsoft Defender portal, open Email authentication settings, then DKIM. Choose your domain and copy the two records."),
)

UNKNOWN_SPF = "Ask your email provider: “Which SPF record do I add to my domain?”"
UNKNOWN_DKIM = ("Ask your email provider: “Which DKIM record do I add to my domain?” "
                "If your web host uses cPanel, look under Email Deliverability.")


def is_free(address: str) -> bool:
    return address.rsplit("@", 1)[-1].lower() in FREE_DOMAINS


def find(host: str) -> Provider | None:
    host = host.lower().rstrip(".")
    return next((p for p in PROVIDERS if any(host == h or host.endswith("." + h) for h in p.hosts)), None)


# --- Choices in the email account form ----------------------------------------------------
# Read on 2027-01-01 on the providers' own help pages, except: the zoho.in names follow the zoho.com ones, and the values
# of Brevo and Mailjet and Mailgun's ports come from other sites that quote them. "{domain}" is the part after the @ of
# the customer's address. `username` is filled in only where it is the address ("{email}") or the same for everybody.

def _choice(id, name, host, help, imap="", port=465, security="ssl", username="{email}", service=False) -> dict:
    return {"id": id, "name": name, "host": host, "port": port, "security": security, "imap_host": imap, "imap_port": 993, "help": help,
            "username": username, "service": service}


def _service(id, name, host, help, username="") -> dict:
    """Sends for other addresses. Its sign-in is not a mailbox, and it has no inbox."""
    return _choice(id, name, host, help + " First confirm your From address or its domain there. This service has no inbox, and usually lists returned emails in its own panel.",
                   port=587, security="starttls", username=username, service=True)


_ZOHO = "If two-step sign-in is on, make an app password in your Zoho account and use it here. Turn on IMAP access in Zoho Mail’s settings."
_MAILBOX = ("Most mailboxes use the full email address as the username, and the password of that mailbox. To check them, sign in to your "
            "provider’s webmail with the same two. Sending services give you their own username and key.")
CHOICES = (
    _choice("gmail", "Gmail or Google Workspace", "smtp.gmail.com",
            "Google needs a 16-character app password, not your normal one. Turn on 2-Step Verification, then make one at myaccount.google.com/apppasswords. It stops working when you change your Google password. Some work accounts do not offer it.", "imap.gmail.com"),
    _choice("microsoft", "Microsoft 365", "smtp.office365.com",
            "Your Microsoft 365 admin has to allow “Authenticated SMTP” for this mailbox. Microsoft is ending this way of sending, and it does not let "
            "Clivoy open the bounce inbox. Free Outlook.com and Hotmail addresses do not work.", port=587, security="starttls"),
    _choice("zoho", "Zoho Mail", "smtppro.zoho.com", _ZOHO, "imappro.zoho.com"),
    _choice("zoho-in", "Zoho Mail India (zoho.in)", "smtppro.zoho.in", _ZOHO, "imappro.zoho.in"),
    _choice("namecheap", "Namecheap Private Email", "mail.privateemail.com",
            "In Private Email’s settings, open Connect third-party apps, turn on IMAP and make an application password. Use that here, with your full email address as the username.",
            "mail.privateemail.com"),
    _choice("hostinger", "Hostinger Email", "smtp.hostinger.com",
            "Use your full email address and the mailbox password. If two-step sign-in is on, use an app password.", "imap.hostinger.com"),
    _choice("titan", "Titan Email", "smtp.titan.email",
            "Turn on access for other apps in Titan’s settings. If two-step sign-in is on, use an app password.", "imap.titan.email"),
    _choice("yahoo", "Yahoo Mail", "smtp.mail.yahoo.com", "Yahoo needs an app password, not your normal one. Make it in your Yahoo account’s security settings.", "imap.mail.yahoo.com"),
    _choice("cpanel", "Web hosting email (cPanel)", "mail.{domain}",
            "Use the full email address as the username, and the password of that mailbox, not your cPanel password. To check them, sign in to webmail with the same two. "
            "If the server name does not work, use the one in your web host’s welcome email.", "mail.{domain}"),
    _service("brevo", "Brevo", "smtp-relay.brevo.com", "In Brevo, open SMTP & API, then SMTP. Copy the login shown there as the username, and use an SMTP key as the password, not an API key."),
    _service("sendgrid", "SendGrid", "smtp.sendgrid.net", "The username is the word apikey for everybody. The password is an API key that you make in SendGrid.", "apikey"),
    _service("mailgun", "Mailgun", "smtp.mailgun.org", "Use the SMTP login and password of your sending domain in Mailgun. For a domain in the EU, the server is smtp.eu.mailgun.org."),
    _service("ses", "Amazon SES", "", "In Amazon SES, open SMTP settings. Copy the SMTP endpoint as the server, and create SMTP credentials there. Your normal AWS keys do not work."),
    _service("mailjet", "Mailjet", "in-v3.mailjet.com", "The username is your Mailjet API key, and the password is the secret key."),
    _service("postmark", "Postmark", "smtp.postmarkapp.com", "Use your Server API token as the username and again as the password."),
    _choice("other", "Another provider", "", _MAILBOX, username=""),
)


_ALSO = {"amazonaws.com": "ses", "mailgun.org": "mailgun", "sendinblue.com": "brevo"}


def choice_for(host: str) -> dict:
    """The choice that fits a server name, else the one for any other provider."""
    host = (host or "").lower().rstrip(".")
    known = find(host)
    for c in CHOICES:
        if host and (host in (c["host"], c["imap_host"]) or known and find(c["host"]) is known
                     or any(c["id"] == id and host.endswith("." + end) for end, id in _ALSO.items())):
            return c
    return CHOICES[-1]


def login_help(host: str) -> str:
    """What to do when this server refuses the username or password."""
    return choice_for(host)["help"]


def _said(raw) -> str:
    if isinstance(raw, BaseException):
        raw = raw.args[0] if raw.args and isinstance(raw.args[0], bytes) else str(raw)
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    return " ".join(text.split())[:300].rstrip(".")


def refused(host: str, raw) -> str:
    return f"The server refused the username or password. {login_help(host)} Server said: {_said(raw)}."


def inbox_problem(host: str, e: Exception) -> str:
    """Why an inbox did not open, in plain words."""
    if isinstance(e, imaplib.IMAP4.error):
        if re.search(r"auth|log ?in|credential|password", str(e), re.I):
            return refused(host, e)
        return f"The server said: {_said(e)}."
    if isinstance(e, OSError):
        return f"Could not connect. Check the inbox server name and port. ({_said(e)})"
    return str(e)[:300]
