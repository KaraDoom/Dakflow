import csv
import io
import re
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AfterValidator, BaseModel, EmailStr, Field, TypeAdapter, ValidationError, field_validator, model_validator
from sqlalchemy import func, select

from . import ledger, sender, tax
from .config import limits
from .errors import Problem
from .models import Batch, Business, Invoice, InvoiceItem, RequestKey, Send, SmtpAccount, TaxCounter
from .render import make_file, symbol
from .timeutil import today



def _plain(value: str) -> str:
    if not value.isascii():
        raise ValueError("is not a valid email address")
    return value.lower()


Email = Annotated[EmailStr, AfterValidator(_plain)]


class ItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    hsn: str = Field(default="", max_length=20)
    tax_rate: Decimal = Decimal(0)  # empty means no tax

    _hsn = field_validator("hsn")(lambda v: tax.read_hsn(v))

    @field_validator("tax_rate", mode="before")
    @classmethod
    def rate(cls, v):
        return tax.read_rate(cls.no_floats(v))

    @field_validator("quantity", "unit_price", mode="before")
    @classmethod
    def no_floats(cls, v):
        if isinstance(v, float):
            raise ValueError("send amounts as text, not as decimal numbers")
        return v

    @property
    def amount(self) -> Decimal:
        return tax.paise(self.quantity * self.unit_price)


class InvoiceIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    client_email: Email
    client_address: str = Field(default="", max_length=600)
    issue_date: date
    due_date: date | None = None
    notes: str = Field(default="", max_length=2000)
    items: list[ItemIn] = Field(min_length=1, max_length=100)
    # Only used when an item has a tax rate above 0.
    tax_type: Literal["", "tax", "gst"] = ""  # empty means the default in Settings
    client_tax_id: str = Field(default="", max_length=40)
    place_of_supply: str = Field(default="", max_length=60)
    reverse_charge: bool = False
    prices_include_tax: bool = False

    _place = field_validator("place_of_supply")(lambda v: tax.read_state(v))

    @model_validator(mode="after")
    def check(self):
        if self.due_date and self.due_date < self.issue_date:
            raise ValueError("The due date is before the invoice date")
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


def fill(inv: Invoice, data: InvoiceIn, biz: Business, r: tax.Result) -> None:
    inv.client_name, inv.client_email = data.client_name.strip(), data.client_email
    inv.client_address, inv.notes = data.client_address.strip(), data.notes.strip()
    inv.issue_date, inv.due_date = data.issue_date, data.due_date
    inv.items = [InvoiceItem(business_id=inv.business_id, position=n, description=i.description.strip(),
                             quantity=i.quantity, unit_price=i.unit_price, amount=i.amount)
                 for n, i in enumerate(data.items)]
    inv.total, inv.tax_kind = r.total, r.kind
    if not inv.proposal_id:  # an accepted proposal keeps the currency that the client agreed to
        inv.currency = biz.currency
    gst, taxed = r.kind == "gst", bool(r.kind)
    inv.tax_name = "GST" if gst else biz.tax_name if taxed else ""
    inv.tax_year = tax.tax_year(data.issue_date) if gst else ""
    inv.seller_tax_id, inv.seller_state = (biz.gstin, biz.state_code) if gst else (biz.tax_number if taxed else "", "")
    client_id = data.client_tax_id.strip()
    inv.client_tax_id = tax.read_gstin(client_id) if gst else client_id if taxed else ""
    inv.place_of_supply = r.place
    inv.reverse_charge, inv.prices_include_tax = gst and data.reverse_charge, taxed and data.prices_include_tax
    for part, column in (("taxable", "taxable_total"), ("cgst", "cgst_total"), ("sgst", "sgst_total"),
                         ("igst", "igst_total"), ("other", "other_tax_total")):
        setattr(inv, column, r.sum(part) if taxed else None)
    for item, i, x in zip(inv.items, data.items, r.lines):  # no lines when there is no tax
        item.hsn, item.tax_rate, item.taxable = i.hsn if gst else "", i.tax_rate, x.taxable
        item.cgst, item.sgst, item.igst, item.other_tax = x.cgst, x.sgst, x.igst, x.other


def tax_counter(s, business_id: UUID, year: str) -> TaxCounter:
    row = s.get(TaxCounter, (business_id, year))
    if not row:
        row = TaxCounter(business_id=business_id, tax_year=year, next_number=1)
        s.add(row)
    return row


def _new_number(s, biz: Business, kind: str, day: date) -> str:
    """The business must be locked, so two invoices can never take the same number. GST tax invoices
    have their own numbers, which start again every financial year."""
    if kind == "gst":
        year = tax.tax_year(day)
        counter = tax_counter(s, biz.id, year)
    while True:
        if kind == "gst":
            number = f"{biz.tax_invoice_prefix}{year}/{counter.next_number:04d}"
            if len(number) > 16:
                raise Problem("The next tax invoice number is longer than 16 characters. Change it in Settings.")
            counter.next_number += 1
        else:
            number = f"{biz.invoice_prefix}{biz.next_invoice_number:04d}"
            biz.next_invoice_number += 1
        if not s.scalar(select(Invoice.id).where(Invoice.business_id == biz.id, Invoice.number == number)):
            return number


def create(s, biz: Business, data: InvoiceIn, **proposal) -> Invoice:
    """The business must be locked. `proposal` is proposal_id, currency and check_tax."""
    r = tax.work_out(biz, data)
    number = _new_number(s, biz, r.kind, data.issue_date)
    inv = Invoice(id=uuid4(), business_id=biz.id, number=number, public_token=secrets.token_urlsafe(24), **proposal)
    fill(inv, data, biz, r)
    s.add(inv)
    s.flush()
    return inv


def _never_sent(s, inv: Invoice) -> bool:
    return not s.scalar(select(func.count()).select_from(Send).where(
        Send.invoice_id == inv.id, Send.status.not_in(["failed", "cancelled"])))


def update(s, biz: Business, inv: Invoice, data: InvoiceIn) -> None:
    if inv.status not in ("draft", "failed") or not _never_sent(s, inv):
        raise Problem("This invoice was already sent, so it cannot be changed. Create a new one instead.", 409)
    r = tax.work_out(biz, data)
    # GST tax invoices are numbered apart, by financial year, so a draft that moves gets a new number.
    was, will = inv.tax_kind == "gst" and inv.tax_year, r.kind == "gst" and tax.tax_year(data.issue_date)
    if was != will:
        inv.number = _new_number(s, biz, r.kind, data.issue_date)
    fill(inv, data, biz, r)


def delete(s, inv: Invoice) -> None:
    if s.scalar(select(func.count()).select_from(Send).where(Send.invoice_id == inv.id)):
        raise Problem("Only drafts that were never sent can be deleted.", 409)
    s.delete(inv)


def queue(s, biz: Business, account: SmtpAccount, invoice_ids: list[UUID]) -> Batch:
    """Queue one email per invoice. The business must be locked."""
    if biz.status != "active":
        raise Problem("Your account is suspended. Contact us.", 403)
    ids = list(dict.fromkeys(invoice_ids))
    invoices = {i.id: i for i in s.scalars(select(Invoice).where(
        Invoice.business_id == biz.id, Invoice.id.in_(ids)).with_for_update())}
    if len(invoices) != len(ids):
        raise Problem("One of these invoices was not found.", 404)
    blocked = sender.blocked_emails(s, biz.id, [i.client_email for i in invoices.values()])
    for inv in invoices.values():
        if inv.taken_down_at:
            raise Problem(f"Invoice {inv.number} was taken down and cannot be sent.", 409)
        if inv.check_tax:
            raise Problem(f"Invoice {inv.number} comes from an uploaded proposal. Open it, check the tax, and tick the box first.", 409)
        if inv.status in ("queued", "unknown"):
            raise Problem(f"Invoice {inv.number} is already being sent or has an unclear result.", 409)
        if inv.client_email in blocked:
            why = "opted out of your emails" if blocked[inv.client_email] == "opt_out" else "bounced before"
            raise Problem(f"{inv.client_email} {why}, so invoice {inv.number} cannot be emailed. "
                          "Remove it, or download the PDF and share it another way.", 409)
    sends = []
    for invoice_id in ids:
        inv = invoices[invoice_id]
        # A resend uses the file that was already sent; otherwise make it now.
        file_id = s.scalar(select(Send.file_id).where(Send.invoice_id == inv.id, Send.status == "accepted")
                           .order_by(Send.created_at.desc()).limit(1))
        if not file_id:
            if inv.tax_kind == "gst" and (inv.seller_tax_id != biz.gstin or not biz.address.strip()):
                raise Problem(f"Your GSTIN or address changed after invoice {inv.number} was saved. "
                              "Check them in Settings, then open the invoice, save it again and send it.", 409)
            f = make_file(biz, inv)
            s.add(f)
            s.flush()
            file_id = f.id
        sends.append({"kind": "invoice", "invoice_id": inv.id, "file_id": file_id, "to_email": inv.client_email})
        inv.status = "queued"
    return sender.queue(s, account, sends)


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
    "tax_rate": ("Tax rate (%)", False, ("tax rate (%)", "tax rate", "tax %", "tax rate %", "tax", "gst rate", "gst %", "gst rate %", "gst", "vat", "vat %", "vat rate")),
    "cgst": ("CGST (%)", False, ("cgst (%)", "cgst", "cgst %", "cgst rate", "cgst rate %")),
    "sgst": ("SGST (%)", False, ("sgst (%)", "sgst", "sgst %", "sgst rate", "sgst rate %", "sgst/utgst", "utgst")),
    "igst": ("IGST (%)", False, ("igst (%)", "igst", "igst %", "igst rate", "igst rate %")),
    "prices_include_tax": ("Prices include tax", False, ("prices include tax", "price includes tax", "tax included", "tax inclusive")),
    "client_tax_id": ("Client tax number", False, ("client tax number", "client gstin", "customer gstin", "gstin", "gst number", "gst no", "vat number", "tax number")),
    "place_of_supply": ("Place of supply", False, ("place of supply", "supply state", "state")),
    "hsn": ("HSN/SAC", False, ("hsn/sac", "hsn sac", "hsn", "sac", "hsn code", "sac code", "hsn/sac code")),
    "reverse_charge": ("Reverse charge", False, ("reverse charge", "rcm")),
}
TAX_FIELDS = {"tax_rate", "cgst", "sgst", "igst", "client_tax_id", "place_of_supply", "hsn", "reverse_charge", "prices_include_tax"}
TAX_READERS = {"client_tax_id": tax.read_gstin, "place_of_supply": tax.read_state, "hsn": tax.read_hsn,
               "reverse_charge": tax.read_yes_no, "prices_include_tax": tax.read_yes_no}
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


def guess_mapping(headers: list[str], fields: dict = FIELDS) -> dict[str, str]:
    left = {h.lower().replace("_", " ").strip(): h for h in headers}
    out = {}
    for field, (_, _, names) in fields.items():
        out[field] = next((left.pop(n) for n in names if n in left), "")
    return out


def parse_date(value: str, label: str) -> date | None:
    if not value:
        return None
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(value, f).date()
        except ValueError:
            pass
    raise Problem(f"{label} “{value}” is not a date. Use a form like 31/12/2026.")


def _number(value: str, label: str, currency: str) -> Decimal:
    signs = {currency, symbol(currency).strip()} | ({"rs.", "rs"} if currency == "INR" else {"$"} if "$" in symbol(currency) else set())
    signs = "|".join(re.escape(x) for x in sorted(signs, key=len, reverse=True))
    clean = re.sub(rf"^({signs})\s*", "", value.strip(), flags=re.I).replace(",", "")
    try:
        n = Decimal(clean)
    except InvalidOperation:
        raise Problem(f"{label} “{value}” is not a number.")
    if not n.is_finite():
        raise Problem(f"{label} “{value}” is not a number.")
    return n


def _csv_rate(get) -> tuple[Decimal, str]:
    """The tax rate of a row, and "half" or "igst" if the file has a rate for CGST and SGST, or for IGST."""
    rate = tax.read_rate(get("tax_rate"))
    parts = {}
    for name in ("cgst", "sgst", "igst"):
        try:
            parts[name] = tax.read_rate(get(name), name.upper())
        except ValueError as e:
            raise ValueError(f"{e}. Enter the rate, not the amount")
    if not any(parts.values()):
        return rate, ""
    if parts["cgst"] != parts["sgst"]:
        raise ValueError("CGST and SGST must have the same rate")
    if parts["cgst"] and parts["igst"]:
        raise ValueError("Use CGST and SGST, or IGST, but not both")
    whole = sum(parts.values())
    if rate and rate != whole:
        raise ValueError(f"Tax rate {tax.nice_rate(rate)}% does not match CGST, SGST and IGST, which make {tax.nice_rate(whole)}%")
    return whole, "igst" if parts["igst"] else "half"


def parse_row(row: dict[str, str], mapping: dict[str, str], biz: Business) -> tuple[InvoiceIn | None, tax.Result | None, list[str]]:
    get = lambda f: row.get(mapping.get(f) or "", "").strip()
    errors, values = [], {}
    split = ""
    try:
        values["tax_rate"], split = _csv_rate(get)
    except ValueError as e:
        errors.append(f"{e}.")
    taxed = values.get("tax_rate") != 0  # without tax, the other tax columns are not used
    kind = values["tax_type"] = "gst" if split else biz.default_tax
    for field, (label, required, _) in FIELDS.items():
        value = get(field)
        if field in ("tax_rate", "cgst", "sgst", "igst"):
            continue
        if field in TAX_READERS:
            if taxed and (kind == "gst" or field in ("reverse_charge", "prices_include_tax")):
                try:
                    values[field] = TAX_READERS[field](value, "Client GSTIN" if field == "client_tax_id" else label)
                except ValueError as e:
                    errors.append(f"{e}.")
            elif taxed and field == "client_tax_id":
                values[field] = value
            continue
        if required and not value:
            errors.append(f"{label} is empty.")
            continue
        try:
            if field in ("issue_date", "due_date"):
                values[field] = parse_date(value, label)
            elif field in ("unit_price", "quantity"):
                values[field] = _number(value or "1", label, biz.currency)
            else:
                values[field] = value
            if field == "client_email":
                TypeAdapter(Email).validate_python(value)
        except Problem as e:
            errors.append(e.message)
        except ValidationError:
            errors.append(f"{label} is not a valid email address.")
    if errors:
        return None, None, errors
    item = {k: values.pop(k) for k in ("description", "quantity", "unit_price", "tax_rate", "hsn") if k in values}
    values["issue_date"] = values["issue_date"] or today(biz.timezone)
    if split == "half" and not values["place_of_supply"] and not values["client_tax_id"]:
        values["place_of_supply"] = biz.state_code  # CGST and SGST mean the same state
    try:
        data = InvoiceIn(**values, items=[item])
        result = tax.work_out(biz, data)
        if split == "half" and result.place != biz.state_code:
            raise Problem("This row has CGST and SGST, but the place of supply is another state. Use IGST, or correct the place of supply.")
        if split == "igst" and result.place == biz.state_code:
            raise Problem("This row has IGST, but the place of supply is your own state. Use CGST and SGST, or correct the place of supply.")
        return data, result, []
    except ValidationError as e:
        return None, None, [explain(x) for x in e.errors()]
    except Problem as e:
        return None, None, [e.message]


def explain(error: dict) -> str:
    """A pydantic error in plain words."""
    names = {**{k: v[0] for k, v in FIELDS.items()}, "items": "Items", "expires_on": "Expiry date"}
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


def mapped_rows(content: str, mapping: dict[str, str], fields: dict) -> list[dict[str, str]]:
    headers, rows = read_csv(content)
    unknown = [v for v in mapping.values() if v and v not in headers]
    if unknown:
        raise Problem(f"The file has no column called “{unknown[0]}”.")
    missing = [label for f, (label, required, _) in fields.items() if required and not mapping.get(f)]
    if missing:
        raise Problem(f"Choose a column for: {', '.join(missing)}.")
    return rows


def preview(content: str, mapping: dict[str, str], biz: Business) -> list[dict]:
    out = []
    for n, row in enumerate(mapped_rows(content, mapping, FIELDS), start=2):
        data, result, errors = parse_row(row, mapping, biz)
        out.append({"row": n, "errors": errors, "data": data, "result": result})
    return out
