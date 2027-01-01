"""One email to many people: read the addresses, leave out who must not get it, and queue the rest."""
import re
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from . import sender
from .config import limits
from .errors import Problem
from .invoicing import Email
from .models import Business, Send


def addresses(text: str) -> list[str]:
    """Pasted addresses, one per line or with commas. Each one counts once."""
    check, wanted, wrong = TypeAdapter(Email), [], []
    for part in filter(None, re.split(r"[\s,;]+", text)):
        try:
            wanted.append(check.validate_python(part.strip("<>")))
        except ValidationError:
            wrong.append(part[:80])
    if wrong:
        raise Problem("These are not email addresses: " + ", ".join(wrong[:5]) + (" and more" if len(wrong) > 5 else ""),
                      field="emails")
    wanted = list(dict.fromkeys(wanted))
    if not wanted:
        raise Problem("Add at least one email address.", field="emails")
    if len(wanted) > limits()["invitation_max_emails"]:
        raise Problem(f"Send to at most {limits()['invitation_max_emails']} people at a time.", field="emails")
    return wanted


def allowed(business: Business, people: int) -> None:
    if business.status != "active":
        raise Problem("Your account is suspended. Contact us.", 403)
    if people > 1 and "bulk" in business.features_off:
        raise Problem("Sending to many people at once is turned off for your account. Send one at a time, or contact us.", 403)


def queue(s, business_id: UUID, account_id: UUID, wanted: list[str], kind: str, column, id: UUID, what: str) -> dict:
    """Each address gets the same thing once. The business must be locked."""
    have = set(s.scalars(select(Send.to_email).where(
        column == id, Send.kind.in_([kind, "meet"]), Send.to_email.in_(wanted), Send.status.not_in(["failed", "cancelled"]), Send.bounced_at.is_(None))))
    blocked = sender.blocked_emails(s, business_id, wanted)
    emails = [e for e in wanted if e not in have and e not in blocked]
    if not emails:
        raise Problem(f"Everyone on this list already has the {what}, opted out or bounced before.", 409)
    sender.queue(s, sender.usable_account(s, account_id), [{"kind": kind, column.key: id, "to_email": e} for e in emails])
    return {"queued": len(emails), "already": len(have), "blocked": len(blocked.keys() - have)}
