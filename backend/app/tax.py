"""Tax on invoices.

An invoice has tax when at least one item has a rate above 0. There are two kinds:
- "tax": any tax, with the name and rates that the business chooses. Every business starts with it.
- "gst": the Indian rules apply (CGST and SGST, or IGST). It needs a GSTIN and must be chosen: as the
  default in Settings, on the invoice, or by CGST, SGST or IGST columns in a CSV file.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .config import plans
from .errors import Problem

PAISE = Decimal("0.01")
MAX_TOTAL = Decimal("999999999.99")
ADDRESS_NEEDED_FROM = Decimal(50_000)  # Rule 46(e): the address of a client without a GSTIN

STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}
# Union territories without their own legislature. Their half of the tax is called UTGST.
UTGST = {"04", "26", "31", "35", "38", "97"}
SHORT = dict(zip(
    "JK HP PB CH UK HR DL RJ UP BR SK AR NL MN MZ TR ML AS WB JH OD CG MP GJ DN MH KA GA LD KL TN PY AN TS AD LA".split(),
    STATES)) | {"AP": "37", "TG": "36", "OR": "21", "UT": "05"}
OLD_NAMES = {"orissa": "21", "pondicherry": "34", "uttaranchal": "05", "new delhi": "07", "daman and diu": "26",
             "dadra and nagar haveli": "26"}


# --- Reading values. Each raises ValueError with words that can be shown to the person. ---------

CODE = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_digit(first14: str) -> str:
    total = 0
    for n, c in enumerate(first14):
        product = CODE.index(c) * (n % 2 + 1)
        total += product // 36 + product % 36
    return CODE[-total % 36]


def read_gstin(value: str, label: str = "GSTIN") -> str:
    v = "".join(value.split()).upper()
    if not v:
        return ""
    if len(v) != 15:
        raise ValueError(f"{label} must have 15 characters, but this one has {len(v)}")
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", v):
        raise ValueError(f"{label} is not valid. It should look like 27ABCDE1234F1Z5")
    if v[:2] not in STATES:
        raise ValueError(f"{label} is not valid. It starts with {v[:2]}, which is not a state code")
    if gstin_check_digit(v[:14]) != v[14]:
        raise ValueError(f"{label} is not valid. One of its characters is wrong")
    return v


def read_state(value: str, label: str = "Place of supply") -> str:
    """Takes a code, a name, a short name, or forms such as "27-Maharashtra"."""
    v = " ".join(value.replace("&", " and ").split())
    if not v:
        return ""
    if m := re.fullmatch(r"(\d{1,2})(?:\s*[-:]\s*(.+))?", v) or re.fullmatch(r"(.+?)\s*\((\d{1,2})\)", v):
        code = next(g for g in m.groups() if g and g.isdigit()).zfill(2)
    else:
        name = v.lower()
        code = SHORT.get(v.upper()) or OLD_NAMES.get(name) or next((c for c, n in STATES.items() if n.lower() == name), "")
    if code not in STATES:
        raise ValueError(f"{label} “{value}” is not a state or union territory of India")
    return code


def read_rate(value, label: str = "Tax rate") -> Decimal:
    """Empty means 0."""
    text = str(value if value is not None else "").strip().removesuffix("%").strip()
    if not text:
        return Decimal(0)
    try:
        rate = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{label} “{value}” is not a number")
    if not rate.is_finite() or not 0 <= rate <= 100:
        raise ValueError(f"{label} “{value}” must be between 0 and 100")
    if rate != rate.quantize(Decimal("0.001")):
        raise ValueError(f"{label} “{value}” has too many digits after the point")
    return rate


def read_yes_no(value: str, label: str) -> bool:
    v = value.strip().lower()
    if v in ("yes", "y", "true", "1"):
        return True
    if v in ("", "no", "n", "false", "0"):
        return False
    raise ValueError(f"{label} “{value}” is not clear. Write yes or no")


def read_hsn(value: str, label: str = "HSN/SAC") -> str:
    v = "".join(value.split())
    if v and not re.fullmatch(r"[0-9]{4}|[0-9]{6}|[0-9]{8}", v):
        raise ValueError(f"{label} “{value}” must be 4, 6 or 8 digits")
    return v


def gst_rates() -> list[str]:
    return plans()["gst_rates"]


def nice_rate(rate) -> str:
    text = f"{Decimal(rate):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def tax_year(day: date) -> str:
    """The Indian financial year, April to March: 2027-01-04 -> 26-27"""
    first = day.year if day.month >= 4 else day.year - 1
    return f"{first % 100:02d}-{(first + 1) % 100:02d}"


# --- The calculation -----------------------------------------------------------------------

def paise(value: Decimal) -> Decimal:
    return value.quantize(PAISE, ROUND_HALF_UP)


@dataclass(frozen=True)
class Line:
    taxable: Decimal
    cgst: Decimal = Decimal(0)
    sgst: Decimal = Decimal(0)
    igst: Decimal = Decimal(0)
    other: Decimal = Decimal(0)


def line(amount: Decimal, rate: Decimal, split: str, included: bool) -> Line:
    """`split` is "half" (CGST and SGST), "igst" or "other". With tax included, the parts add up
    to exactly `amount`, and CGST always equals SGST."""
    base = 100 + rate if included else Decimal(100)
    if split == "half":
        half = paise(amount * rate / (2 * base))
        return Line(amount - 2 * half if included else amount, cgst=half, sgst=half)
    tax = paise(amount * rate / base)
    return Line(amount - tax if included else amount, **{split: tax})


@dataclass(frozen=True)
class Result:
    kind: str  # "", "tax" or "gst"
    total: Decimal
    place: str = ""
    lines: tuple[Line, ...] = ()

    def sum(self, part: str) -> Decimal:
        return sum((getattr(x, part) for x in self.lines), Decimal(0))


def work_out(biz, data) -> Result:
    """Check the tax details of an invoice against the business, and calculate it."""
    amounts = [i.amount for i in data.items]
    if not any(i.tax_rate for i in data.items):
        return _limit(Result("", sum(amounts, Decimal(0))))
    if (data.tax_type or biz.default_tax) == "tax":
        if data.reverse_charge:
            raise Problem("Reverse charge is only for GST invoices.", field="reverse_charge")
        lines = tuple(line(a, i.tax_rate, "other", data.prices_include_tax) for a, i in zip(amounts, data.items))
        r = Result("tax", Decimal(0), lines=lines)
        return _limit(Result("tax", r.sum("taxable") + r.sum("other"), lines=lines))

    if not biz.gstin:
        raise Problem("Only a business with a GSTIN can charge GST. Add your GSTIN in Settings, or use plain tax.", field="tax_type")
    if biz.currency != "INR":
        raise Problem("GST invoices must be in rupees. Change the currency in Settings, or use plain tax.", field="tax_type")
    if not biz.address.strip():
        raise Problem("Add your business address in Settings first. A tax invoice must show it.")
    try:
        client = read_gstin(data.client_tax_id, "Client GSTIN")
    except ValueError as e:
        raise Problem(f"{e}.", field="client_tax_id")
    allowed = [Decimal(r) for r in gst_rates()]
    for n, i in enumerate(data.items):
        if i.tax_rate not in allowed:
            raise Problem(f"Tax rate {nice_rate(i.tax_rate)}% is not a GST rate. Use one of: {', '.join(gst_rates())}.",
                          field=f"items.{n}.tax_rate")
        if client and not i.hsn:
            raise Problem("HSN/SAC is empty. It is needed when the client has a GSTIN.", field=f"items.{n}.hsn")
    place = data.place_of_supply or client[:2]
    if not place:
        raise Problem("Place of supply is empty. Choose the state where the client gets the goods or service.", field="place_of_supply")
    if data.reverse_charge and data.prices_include_tax:
        raise Problem("With reverse charge, prices cannot include tax. Enter prices without tax.", field="prices_include_tax")
    split = "half" if place == biz.state_code else "igst"
    lines = tuple(line(a, i.tax_rate, split, data.prices_include_tax) for a, i in zip(amounts, data.items))
    r = Result("gst", Decimal(0), place, lines)
    if not data.client_address.strip() and (client or r.sum("taxable") >= ADDRESS_NEEDED_FROM):
        raise Problem("Client address is empty. A tax invoice needs it when the client has a GSTIN, or from ₹50,000.",
                      field="client_address")
    # Under reverse charge the client pays the tax to the government, not to the business.
    tax = Decimal(0) if data.reverse_charge else r.sum("cgst") + r.sum("sgst") + r.sum("igst")
    return _limit(Result("gst", r.sum("taxable") + tax, place, lines))


def _limit(r: Result) -> Result:
    if r.total > MAX_TOTAL:
        raise Problem("The total is too large.")
    return r
