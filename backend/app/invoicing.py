import csv
import io
import re
import secrets
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from email.utils import make_msgid
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import AfterValidator, BaseModel, EmailStr, Field, TypeAdapter, ValidationError, field_validator, model_validator
from sqlalchemy import func, select

from . import ledger
from .config import limits
from .errors import Problem
from .models import Batch, Business, Invoice, InvoiceItem, RequestKey, Send, SmtpAccount, Suppression
from .render import make_file
from .timeutil import today



def _plain(value: str) -> str:
    if not value.isascii():
        raise ValueError("is not a valid email address")
    return value.lower()


Email = Annotated[EmailStr, AfterValidator(_plain)]
PAISE = Decimal("0.01")
MAX_TOTAL = Decimal("999999999.99")


class ItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)

    @field_validator("quantity", "unit_price", mode="before")
    @classmethod
    def no_floats(cls, v):
        if isinstance(v, float):
            raise ValueError("send amounts as text, not as decimal numbers")
        return v

    @property
    def amount(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(PAISE, ROUND_HALF_UP)


class InvoiceIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    client_email: Email
    client_address: str = Field(default="", max_length=600)
    issue_date: date
    due_date: date | None = None
    notes: str = Field(default="", max_length=2000)
    items: list[ItemIn] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check(self):
        if self.due_date and self.due_date < self.issue_date:
            raise ValueError("The due date is before the invoice date")
        if sum(i.amount for i in self.items) > MAX_TOTAL:
            raise ValueError("The total is too large")
        return self


def once(s, business_id: UUID, key: str, make) -> dict:
    """Run `make` once per key. The business row is locked first, so a double-click waits and
    then gets the first result back."""
    ledger.lock_business(s, business_id)
    seen = s.get(RequestKey, (business_id, key))
    if seen:
        return seen.result
    result = make()
    s.add(RequestKey(business_id=business_id, key=key, result=result))
    s.flush()
    return result


def _fill(inv: Invoice, data: InvoiceIn) -> None:
    inv.client_name, inv.client_email = data.client_name.strip(), data.client_email
    inv.client_address, inv.notes = data.client_address.strip(), data.notes.strip()
    inv.issue_date, inv.due_date = data.issue_date, data.due_date
    inv.items = [InvoiceItem(business_id=inv.business_id, position=n, description=i.description.strip(),
                             quantity=i.quantity, unit_price=i.unit_price, amount=i.amount)
                 for n, i in enumerate(data.items)]
    inv.total = sum((i.amount for i in inv.items), Decimal(0))


def create(s, biz: Business, data: InvoiceIn) -> Invoice:
    """The business must be locked, so two invoices can never take the same number."""
    while True:
        number = f"{biz.invoice_prefix}{biz.next_invoice_number:04d}"
        biz.next_invoice_number += 1
        if not s.scalar(select(Invoice.id).where(Invoice.business_id == biz.id, Invoice.number == number)):
            break
    inv = Invoice(id=uuid4(), business_id=biz.id, number=number, public_token=secrets.token_urlsafe(24))
    _fill(inv, data)
    s.add(inv)
    s.flush()
    return inv


def _never_sent(s, inv: Invoice) -> bool:
    return not s.scalar(select(func.count()).select_from(Send).where(
        Send.invoice_id == inv.id, Send.status != "failed"))


def update(s, inv: Invoice, data: InvoiceIn) -> None:
    if inv.status not in ("draft", "failed") or not _never_sent(s, inv):
        raise Problem("This invoice was already sent, so it cannot be changed. Create a new one instead.", 409)
    _fill(inv, data)


def delete(s, inv: Invoice) -> None:
    if s.scalar(select(func.count()).select_from(Send).where(Send.invoice_id == inv.id)):
        raise Problem("Only drafts that were never sent can be deleted.", 409)
    s.delete(inv)


def queue(s, biz: Business, account: SmtpAccount, invoice_ids: list[UUID]) -> Batch:
    """Queue one email per invoice and hold the emails. The business must be locked."""
    if biz.status != "active":
        raise Problem("Your account is suspended. Contact us.", 403)
    if account.deleted_at or account.status != "ok":
        raise Problem("Test this email account before sending with it.", 409)
    ids = list(dict.fromkeys(invoice_ids))
    invoices = {i.id: i for i in s.scalars(select(Invoice).where(
        Invoice.business_id == biz.id, Invoice.id.in_(ids)).with_for_update())}
    if len(invoices) != len(ids):
        raise Problem("One of these invoices was not found.", 404)
    emails = {i.client_email for i in invoices.values()}
    blocked = dict(s.execute(select(Suppression.email, Suppression.reason).where(
        Suppression.business_id == biz.id, Suppression.email.in_(emails))).all())
    for inv in invoices.values():
        if inv.taken_down_at:
            raise Problem(f"Invoice {inv.number} was taken down and cannot be sent.", 409)
        if inv.status in ("queued", "unknown"):
            raise Problem(f"Invoice {inv.number} is already being sent or has an unclear result.", 409)
        if inv.client_email in blocked:
            why = "opted out of your emails" if blocked[inv.client_email] == "opt_out" else "bounced before"
            raise Problem(f"{inv.client_email} {why}, so invoice {inv.number} cannot be emailed. "
                          "Remove it, or download the PDF and share it another way.", 409)
    batch = Batch(id=uuid4(), business_id=biz.id, smtp_account_id=account.id, size=len(ids))
    s.add(batch)
    s.flush()
    domain = account.from_email.split("@")[1]
    sends = []
    for invoice_id in ids:
        inv = invoices[invoice_id]
        # A resend uses the file that was already sent; otherwise make it now.
        file_id = s.scalar(select(Send.file_id).where(Send.invoice_id == inv.id, Send.status == "accepted")
                           .order_by(Send.created_at.desc()).limit(1))
        if not file_id:
            f = make_file(biz, inv)
            s.add(f)
            s.flush()
            file_id = f.id
        sends.append(Send(id=uuid4(), business_id=biz.id, batch_id=batch.id, smtp_account_id=account.id,
                          invoice_id=inv.id, file_id=file_id, to_email=inv.client_email,
                          message_id=make_msgid(domain=domain)))
        inv.status = "queued"
    s.add_all(sends)
    s.flush()
    ledger.hold(s, biz.id, [x.id for x in sends])
    return batch


# --- CSV ---------------------------------------------------------------------------------

FIELDS = {
    "client_name": ("Client name", True, ("client name", "client", "customer", "customer name", "name", "bill to")),
    "client_email": ("Client email", True, ("client email", "email", "customer email", "email address", "e-mail")),
    "client_address": ("Client address", False, ("client address", "address", "customer address")),
    "description": ("Description", True, ("description", "item", "service", "product", "particulars", "details")),
    "quantity": ("Quantity", False, ("quantity", "qty", "units")),
    "unit_price": ("Price", True, ("price", "unit price", "rate", "amount", "total")),
    "issue_date": ("Invoice date", False, ("invoice date", "issue date", "date")),
    "due_date": ("Due date", False, ("due date", "due", "pay by")),
    "notes": ("Notes", False, ("notes", "note", "remarks")),
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y")


def decode_csv(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise Problem("This file could not be read. Save it as CSV (UTF-8) and try again.")


def read_csv(content: str) -> tuple[list[str], list[dict[str, str]]]:
    try:
        dialect = csv.Sniffer().sniff(content[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = [r for r in csv.reader(io.StringIO(content, newline=""), dialect) if any(c.strip() for c in r)]
    except csv.Error:
        raise Problem("This is not a valid CSV file.")
    if len(rows) < 2:
        raise Problem("The file needs a heading row and at least one invoice row.")
    if len(rows) - 1 > limits()["csv_max_rows"]:
        raise Problem(f"The file has {len(rows) - 1} rows. The most allowed is {limits()['csv_max_rows']}.")
    headers = [h.strip() for h in rows[0]]
    if "" in headers or len(set(headers)) != len(headers):
        raise Problem("Every column needs its own heading.")
    return headers, [dict(zip(headers, (c.strip() for c in r + [""] * len(headers)))) for r in rows[1:]]


def guess_mapping(headers: list[str]) -> dict[str, str]:
    left = {h.lower().replace("_", " ").strip(): h for h in headers}
    out = {}
    for field, (_, _, names) in FIELDS.items():
        out[field] = next((left.pop(n) for n in names if n in left), "")
    return out


def _date(value: str, label: str) -> date | None:
    if not value:
        return None
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(value, f).date()
        except ValueError:
            pass
    raise Problem(f"{label} “{value}” is not a date. Use a form like 31/12/2026.")


def _number(value: str, label: str) -> Decimal:
    clean = re.sub(r"^(rs\.?|inr|₹)\s*", "", value.strip(), flags=re.I).replace(",", "")
    try:
        n = Decimal(clean)
    except InvalidOperation:
        raise Problem(f"{label} “{value}” is not a number.")
    if not n.is_finite():
        raise Problem(f"{label} “{value}” is not a number.")
    return n


def parse_row(row: dict[str, str], mapping: dict[str, str]) -> tuple[InvoiceIn | None, list[str]]:
    get = lambda f: row.get(mapping.get(f) or "", "").strip()
    errors, values = [], {}
    for field, (label, required, _) in FIELDS.items():
        value = get(field)
        if required and not value:
            errors.append(f"{label} is empty.")
            continue
        try:
            if field in ("issue_date", "due_date"):
                values[field] = _date(value, label)
            elif field in ("unit_price", "quantity"):
                values[field] = _number(value or "1", label)
            else:
                values[field] = value
            if field == "client_email":
                TypeAdapter(Email).validate_python(value)
        except Problem as e:
            errors.append(e.message)
        except ValidationError:
            errors.append(f"{label} is not a valid email address.")
    if errors:
        return None, errors
    item = {k: values.pop(k) for k in ("description", "quantity", "unit_price")}
    values["issue_date"] = values["issue_date"] or today()
    try:
        return InvoiceIn(**values, items=[item]), []
    except ValidationError as e:
        return None, [explain(x) for x in e.errors()]


def explain(error: dict) -> str:
    """A pydantic error in plain words."""
    names = {**{k: v[0] for k, v in FIELDS.items()}, "items": "Items"}
    field = next((str(p) for p in reversed(error["loc"]) if isinstance(p, str)), "")
    label = names.get(field, field.replace("_", " ").capitalize())
    kind = error["type"]
    if kind == "value_error" and field not in ("client_email", "email"):
        return error["msg"].removeprefix("Value error, ") + "."
    if "email" in field:
        return f"{label} is not a valid email address."
    if kind in ("missing", "string_too_short"):
        return f"{label} is empty."
    if kind == "greater_than":
        return f"{label} must be more than {error['ctx']['gt']}."
    if kind == "greater_than_equal":
        return f"{label} must be {error['ctx']['ge']} or more."
    if kind == "decimal_max_places":
        return f"{label} has too many digits after the point."
    if kind in ("decimal_max_digits", "decimal_whole_digits", "string_too_long"):
        return f"{label} is too long."
    if kind == "too_short":
        return "Add at least one item."
    return f"{label} is not valid."


def preview(content: str, mapping: dict[str, str]) -> list[dict]:
    headers, rows = read_csv(content)
    unknown = [v for v in mapping.values() if v and v not in headers]
    if unknown:
        raise Problem(f"The file has no column called “{unknown[0]}”.")
    missing = [label for f, (label, required, _) in FIELDS.items() if required and not mapping.get(f)]
    if missing:
        raise Problem(f"Choose a column for: {', '.join(missing)}.")
    out = []
    for n, row in enumerate(rows, start=2):
        data, errors = parse_row(row, mapping)
        out.append({"row": n, "errors": errors, "data": data})
    return out
