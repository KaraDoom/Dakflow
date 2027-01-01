"""What we know about email providers: their SPF part, and where they show the DKIM record.

Every value was read on the provider's own help page on 2026-12-31. A provider is added only when
its page states the value; for the rest, the customer is told what to ask for.
"""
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
