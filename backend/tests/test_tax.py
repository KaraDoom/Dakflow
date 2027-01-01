"""Tax on invoices: the calculation, GSTINs, numbers, CSV files, currencies and old invoices."""
import threading
from datetime import date
from decimal import Decimal
from email import message_from_bytes, policy
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app import render, sender, tax
from app.config import settings
from app.db import system_session, tenant_session
from app.models import Invoice, InvoiceFile, TaxCounter
from conftest import OWNER, Client, Tenant

D = Decimal


def gstin(state="27", middle="ABCDE1234F1Z"):
    return state + middle + tax.gstin_check_digit(state + middle)


MINE, SAME, OTHER = gstin("27"), gstin("27", "PQRSX5678K1Z"), gstin("29", "PQRSX5678K1Z")


def setup(t, **values):
    s = t.http.get("/api/settings").json()
    r = t.http.put("/api/settings", json={**s, **values})
    assert r.status_code == 200, r.text
    return t


@pytest.fixture
def gst(tenant):
    return setup(tenant, gstin=MINE, default_tax="gst")


def item(price="100.00", rate="", quantity="1", hsn="9983", **extra):
    return {"description": "Work", "quantity": quantity, "unit_price": price, "tax_rate": rate, "hsn": hsn, **extra}


def post(t, *items, **extra):
    return t.http.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
        "client_name": "Ravi", "client_email": "ravi@example.org", "client_address": "1 Road", "issue_date": "2027-01-04",
        "items": list(items), **extra}})


def make(t, *items, **extra):
    r = post(t, *items, **extra)
    assert r.status_code == 200, r.text
    return t.http.get(f"/api/invoices/{r.json()['id']}").json()


def parts(inv):
    return {p["name"]: p["amount"] for p in inv["tax"]["parts"]}


# --- Calculation ---------------------------------------------------------------------------

def test_same_state_different_state_and_mixed_rates(gst):
    same = make(gst, item("10000", "18"), client_tax_id=SAME)
    assert same["total"] == "11800.00" and same["tax"]["taxable"] == "10000.00"
    assert parts(same) == {"CGST": "900.00", "SGST": "900.00"} and same["tax"]["title"] == "Tax Invoice"
    other = make(gst, item("10000", "18"), client_tax_id=OTHER)
    assert other["total"] == "11800.00" and parts(other) == {"IGST": "1800.00"}
    assert other["tax"]["place_of_supply"] == "Karnataka (29)"
    mixed = make(gst, item("1000", "5"), item("2000", "18"), item("50", ""), client_tax_id=SAME)
    assert mixed["total"] == "3460.00" and parts(mixed) == {"CGST": "205.00", "SGST": "205.00"}
    assert [x["parts"][0]["rate"] for x in mixed["tax"]["items"]] == ["2.5", "9", "0"]
    # The place of supply decides, not the client's own state.
    assert parts(make(gst, item("100", "18"), client_tax_id=OTHER, place_of_supply="27")) == {"CGST": "9.00", "SGST": "9.00"}


def test_rounding_is_half_up_for_each_item(gst):
    # 2.5% of 1.00 is 0.025, so each half is 0.03. Three items make 0.09, not round(0.075).
    inv = make(gst, *[item("1.00", "5")] * 3, place_of_supply="27")
    assert parts(inv) == {"CGST": "0.09", "SGST": "0.09"} and inv["total"] == "3.18"
    assert parts(make(gst, item("0.10", "5"), place_of_supply="29")) == {"IGST": "0.01"}
    assert parts(make(gst, item("333.33", "0.25", "3"), place_of_supply="29")) == {"IGST": "2.50"}


def test_prices_with_tax_keep_the_typed_total(gst):
    inv = make(gst, item("100", "18"), prices_include_tax=True, place_of_supply="27")
    assert inv["total"] == "100.00" and inv["tax"]["taxable"] == "84.74" and parts(inv) == {"CGST": "7.63", "SGST": "7.63"}
    inv = make(gst, item("100", "18"), prices_include_tax=True, place_of_supply="29")
    assert inv["total"] == "100.00" and inv["tax"]["taxable"] == "84.75" and parts(inv) == {"IGST": "15.25"}


@pytest.mark.parametrize("split", ["half", "igst", "other"])
def test_tax_included_always_adds_up(split):
    for rate in (D("0.25"), D("1.5"), D("3"), D("5"), D("18"), D("40"), D("8.875")):
        for n in range(1, 3000, 7):
            amount = D(n) / 100
            x = tax.line(amount, rate, split, True)
            assert x.taxable + x.cgst + x.sgst + x.igst + x.other == amount and x.cgst == x.sgst
            exact = amount * 100 / (100 + rate)
            assert abs(x.taxable - exact) <= D("0.01")


def test_reverse_charge_shows_tax_but_does_not_add_it(gst, smtp):
    inv = make(gst, item("10000", "18"), client_tax_id=OTHER, reverse_charge=True)
    assert inv["total"] == "10000.00" and parts(inv) == {"IGST": "1800.00"}
    r = post(gst, item("10000", "18"), client_tax_id=OTHER, reverse_charge=True, prices_include_tax=True)
    assert r.status_code == 400 and r.json()["field"] == "prices_include_tax"


# --- Plain tax, no tax, currencies ---------------------------------------------------------

def test_empty_rate_means_no_tax(tenant):
    for rate in ("", "0", None):
        inv = make(tenant, item("100", rate), client_tax_id="left over", place_of_supply="27", reverse_charge=True)
        assert inv["tax"] is None and inv["total"] == "100.00" and inv["number"].startswith("INV-")
        assert inv["client_tax_id"] == "" and inv["reverse_charge"] is False and inv["items"][0]["hsn"] == ""


def test_plain_tax_is_the_default_even_with_a_gstin(tenant):
    setup(tenant, tax_name="Sales tax", tax_number="US-1")
    inv = make(tenant, item("100", "8.875"), client_tax_id="ANY-9")
    assert inv["total"] == "108.88" and parts(inv) == {"Sales tax": "8.88"} and inv["number"] == "INV-0001"
    assert inv["tax"]["title"] == "Invoice" and inv["tax"]["seller_id"] == "US-1" and inv["tax"]["client_id"] == "ANY-9"
    setup(tenant, gstin=MINE)
    assert parts(make(tenant, item("100", "10"))) == {"Sales tax": "10.00"}
    assert parts(make(tenant, item("100", "18"), tax_type="gst", place_of_supply="27")) == {"CGST": "9.00", "SGST": "9.00"}
    setup(tenant, default_tax="gst")
    assert parts(make(tenant, item("100", "7"), tax_type="tax")) == {"Sales tax": "7.00"}
    assert post(tenant, item("100", "101")).status_code == 422
    assert tenant.http.post("/api/invoices", json={"key": "k" * 9, "invoice": {"client_name": "x", "client_email": "x@example.org",
                            "issue_date": "2027-01-04", "items": [{**item(), "tax_rate": 0.1}]}}).status_code == 422


def test_currency(tenant, smtp):
    make(tenant, item("50"))
    setup(tenant, currency="USD", payment_link="https://pay.example.com/x")
    inv = make(tenant, item("1234567.5", "10"))
    assert inv["currency"] == "USD"
    for i in tenant.http.get("/api/invoices").json()["rows"]:
        assert tenant.send(i["id"]).status_code == 200
    sender.run_account(tenant.account)
    texts = [message_from_bytes(raw, policy=policy.default).get_body(("plain",)).get_content() for _, raw in smtp.messages]
    assert any("$1,358,024.25" in t for t in texts) and any("₹50.00" in t for t in texts)
    page = tenant.http.get(f"/api/public/invoices/{tenant.http.get('/api/invoices/' + inv['id']).json()['url'].rsplit('/', 1)[1]}").json()
    assert page["upi_url"] == "" and page["currency"] == "USD"  # UPI is for rupees only
    assert tenant.http.get("/api/dashboard").json()["unpaid_totals"] == [
        {"currency": "INR", "total": "50.00"}, {"currency": "USD", "total": "1358024.25"}]
    assert render.money("1234.5", "AED") == "AED 1,234.50" and render.money("1234567.5") == "₹12,34,567.50"
    r = tenant.http.put("/api/settings", json={**tenant.http.get("/api/settings").json(), "currency": "XXX"})
    assert r.status_code == 422 and r.json()["field"] == "currency"


# --- GSTIN and settings --------------------------------------------------------------------

def test_gstin_check():
    assert tax.read_gstin(" 27aapfu0939f1zv ") == "27AAPFU0939F1ZV"
    for bad, why in (("27AAPFU0939F1ZW", "wrong"), ("27AAPFU0939F1Z", "15 characters"), ("99AAPFU0939F1ZV", "state code"),
                     ("27AAPFU09391FZV", "look like")):
        with pytest.raises(ValueError, match=why):
            tax.read_gstin(bad)
    assert [tax.read_state(v) for v in ("7", "27-Maharashtra", "Karnataka (29)", "tamil nadu", "MH", "Jammu & Kashmir")] == [
        "07", "27", "29", "33", "27", "01"]


def test_settings_rules(tenant):
    s = tenant.http.get("/api/settings").json()
    save = lambda **v: tenant.http.put("/api/settings", json={**s, **v})
    assert save(gstin="27ABC").json()["field"] == "gstin"
    assert save(default_tax="gst").json()["field"] == "gstin"
    assert save(gstin=MINE, state_code="29").json()["field"] == "state_code"
    assert save(gstin=MINE, default_tax="gst", currency="USD").json()["field"] == "currency"
    assert save(tax_name="GST").json()["field"] == "tax_name" and save(tax_name="CGST", currency="USD").status_code == 400
    assert save(tax_name="GST", currency="AUD").status_code == 200
    assert save(tax_invoice_prefix="ABCDE").status_code == 422
    assert save(gstin=MINE.lower()).status_code == 200
    saved = tenant.http.get("/api/settings").json()
    assert saved["gstin"] == MINE and saved["state_code"] == "27"
    # An older page that does not know the new fields must not erase them.
    old = {k: s[k] for k in ("name", "email", "phone", "address", "upi_id", "payment_link", "invoice_prefix", "next_invoice_number")}
    assert tenant.http.put("/api/settings", json=old).status_code == 200
    assert tenant.http.get("/api/settings").json()["gstin"] == MINE


def test_gst_invoice_rules(tenant):
    r = post(tenant, item(rate="18"), tax_type="gst", place_of_supply="27")
    assert r.status_code == 400 and "GSTIN" in r.json()["message"]
    setup(tenant, gstin=MINE, default_tax="gst")
    bad = lambda *items, **v: (r := post(tenant, *items, **v)).status_code >= 400 and r.json()["field"]
    assert bad(item(rate="18")) == "place_of_supply"
    assert bad(item(rate="15"), place_of_supply="27") == "items.0.tax_rate"
    assert bad(item(rate="18"), item(rate="18", hsn=""), client_tax_id=SAME) == "items.1.hsn"
    assert bad(item(rate="18", hsn="123"), place_of_supply="27") == "invoice.items.0.hsn"
    assert bad(item(rate="18"), client_tax_id=SAME[:-1] + "?") == "client_tax_id"
    assert bad(item(rate="18"), client_tax_id=SAME, client_address="") == "client_address"
    assert bad(item("50000", "18"), place_of_supply="27", client_address="") == "client_address"
    assert not bad(item("49999.99", "18", hsn=""), place_of_supply="27", client_address="")


def test_union_territory_name(tenant):
    setup(tenant, gstin=gstin("04"), default_tax="gst")
    assert list(parts(make(tenant, item("100", "18"), place_of_supply="04"))) == ["CGST", "UTGST"]
    assert list(parts(make(tenant, item("100", "18"), place_of_supply="27"))) == ["IGST"]


# --- Numbers -------------------------------------------------------------------------------

def test_tax_numbers_follow_the_financial_year(gst):
    args = {"place_of_supply": "27"}
    numbers = [make(gst, item(rate="18"), **args, issue_date=d)["number"] for d in ("2027-03-31", "2027-04-01", "2027-03-30", "2028-04-01")]
    assert numbers == ["GST/26-27/0001", "GST/27-28/0001", "GST/26-27/0002", "GST/28-29/0001"]
    draft = make(gst, item())
    assert draft["number"] == "INV-0001"  # normal invoices keep their own numbers
    body = {"client_name": "R", "client_email": "r@example.org", "issue_date": "2027-03-31", **args}
    put = lambda *items: gst.http.put(f"/api/invoices/{draft['id']}", json={**body, "items": list(items)})
    number = lambda: gst.http.get(f"/api/invoices/{draft['id']}").json()["number"]
    assert put(item(rate="18")).status_code == 200 and number() == "GST/26-27/0003"
    assert put(item(rate="5")).status_code == 200 and number() == "GST/26-27/0003"
    assert put(item()).status_code == 200 and number() == "INV-0002"
    assert tax.tax_year(date(2099, 12, 31)) == "99-00"


def test_tax_numbers_stay_within_16_characters(gst):
    setup(gst, tax_invoice_prefix="ABC/", next_tax_invoice_number=999_999)
    day = {"issue_date": tax_day(), "place_of_supply": "27"}
    assert len(make(gst, item(rate="18"), **day)["number"]) == 16
    assert post(gst, item(rate="18"), **day).status_code == 400
    with system_session() as s, pytest.raises(IntegrityError):
        s.execute(text("UPDATE invoices SET number = 'ABCD/26-27/999999'"))


def tax_day():
    from app.timeutil import today
    return today().isoformat()


def test_numbers_when_created_together(gst):
    out = []
    def one():
        http = Client()
        http.cookies = gst.http.cookies
        r = http.post("/api/invoices", json={"key": uuid4().hex, "invoice": {
            "client_name": "R", "client_email": "r@example.org", "issue_date": "2027-01-04", "place_of_supply": "27", "items": [item(rate="18")]}})
        out.append(r.status_code)
    threads = [threading.Thread(target=one) for _ in range(6)]
    [t.start() for t in threads], [t.join() for t in threads]
    numbers = {r["number"] for r in gst.http.get("/api/invoices").json()["rows"]}
    assert out == [200] * 6 and numbers == {f"GST/26-27/{n:04d}" for n in range(1, 7)}


def test_each_business_has_its_own_tax_numbers(smtp):
    a, b = (setup(Tenant(port=smtp.port), gstin=MINE, default_tax="gst") for _ in range(2))
    for t in (a, b):
        assert make(t, item(rate="18"), place_of_supply="27")["number"] == "GST/26-27/0001"
    with tenant_session(a.id) as s:
        assert [x.business_id for x in s.query(TaxCounter)] == [a.id]
        assert s.execute(text("UPDATE tax_counters SET next_number = 1 WHERE business_id = :b"), {"b": b.id}).rowcount == 0
        assert s.execute(text("SELECT count(*) FROM businesses WHERE gstin <> ''")).scalar() == 1


def test_database_refuses_wrong_sums(gst):
    make(gst, item("100", "18"), place_of_supply="27")
    for change in ("total = total + 1", "cgst_total = 1", "igst_total = 5, total = total + 5", "currency = 'USD'", "seller_tax_id = ''"):
        with system_session() as s, pytest.raises(IntegrityError):
            s.execute(text(f"UPDATE invoices SET {change}"))


# --- CSV -----------------------------------------------------------------------------------

def rows(t, content):
    r = t.http.post("/api/csv/read", files={"file": ("a.csv", content.encode())}).json()
    body = {"content": r["content"], "mapping": r["mapping"]}
    return t.http.post("/api/csv/preview", json=body).json()["rows"], body


def test_csv_with_cgst_and_sgst_columns(tenant):
    setup(tenant, gstin=MINE)  # the default stays plain tax
    got, body = rows(tenant, "Client,Email,Address,Item,Rate,CGST,SGST,IGST,Client GSTIN,State,HSN\n"
                     f"A,a@example.org,X,Work,1000,9%,9%,,{SAME},,9983\n"
                     f"B,b@example.org,X,Work,1000,,,18,{OTHER},,9983\n"
                     "C,c@example.org,X,Work,1000,,,,,,\n"
                     "D,d@example.org,X,Work,1000,9,9,,,,\n"
                     "E,e@example.org,X,Work,1000,9,2.5,,,,\n"
                     "F,f@example.org,X,Work,1000,900,900,,,,\n"
                     f"G,g@example.org,X,Work,1000,9,9,,{OTHER},,9983\n"
                     "H,h@example.org,X,Work,1000,,,18,,MH,\n"
                     f"I,i@example.org,X,Work,1000,7.5,7.5,,{SAME[:-1]}?,,9983\n")
    assert [r.get("total") for r in got[:4]] == ["1180.00", "1180.00", "1000.00", "1180.00"]
    assert "same rate" in got[4]["errors"][0] and "not the amount" in got[5]["errors"][0]
    assert "Use IGST" in got[6]["errors"][0] and "Use CGST and SGST" in got[7]["errors"][0]
    assert got[8]["errors"][0].startswith("Client GSTIN is not valid")
    ids = tenant.http.post("/api/csv/create", json={**body, "key": "k" * 10, "skip_errors": True}).json()["ids"]
    made = [tenant.http.get(f"/api/invoices/{i}").json() for i in ids]
    assert [list(parts(i)) if i["tax"] else None for i in made] == [["CGST", "SGST"], ["IGST"], None, ["CGST", "SGST"]]


def test_csv_tax_rate_follows_the_default(tenant):
    text_ = ("Client,Email,Address,Item,Price,Tax rate,Prices include tax,Place of supply,Reverse charge\n"
             "A,a@example.org,X,Work,110,10%,yes,,\n"
             "B,b@example.org,X,Work,100,,,,\n"
             "C,c@example.org,X,Work,100,abc,,,\n"
             "D,d@example.org,X,Work,100,10,perhaps,,\n")
    got, _ = rows(tenant, text_)
    assert [r.get("total") for r in got[:2]] == ["110.00", "100.00"]
    assert got[2]["errors"] == ["Tax rate “abc” is not a number."] and "Write yes or no" in got[3]["errors"][0]
    setup(tenant, gstin=MINE, default_tax="gst")
    got, _ = rows(tenant, text_ + "E,e@example.org,X,Work,100,18,,Goa,\nF,f@example.org,X,Work,100,18,,,\nG,g@example.org,X,Work,100,18,,Paris,\n")
    assert got[0]["errors"][0].startswith("Tax rate 10% is not a GST rate") or "Place" in got[0]["errors"][0]
    assert got[4]["total"] == "118.00" and got[5]["errors"][0].startswith("Place of supply is empty")
    assert "not a state" in got[6]["errors"][0]


def test_csv_template_and_other_currency(tenant):
    setup(tenant, currency="USD")
    template = tenant.http.get("/api/csv/template").content.decode("utf-8-sig")
    assert len(template.strip().splitlines()) == 1  # columns only, no made-up clients
    got, body = rows(tenant, template + "A,a@example.org,Pune,Work,1,15000,01/01/2027,15/01/2027,Thank you,,,,,,,,,\n"
                     "B,b@example.org,,Work,1,15000,01/01/2027,15/01/2027,,10,no,,,,,,,\n")
    assert [r["errors"] for r in got] == [[], []] and [r["total"] for r in got] == ["15000.00", "16500.00"]
    assert all(body["mapping"].values())
    got, _ = rows(tenant, 'Client,Email,Item,Price\nA,a@example.org,Work,"$1,200.50"\nB,b@example.org,Work,USD 5\nC,c@example.org,Work,₹5\n')
    assert [r.get("total") for r in got] == ["1200.50", "5.00", None]


# --- PDF, page and email -------------------------------------------------------------------

def test_what_the_client_gets(gst, smtp, monkeypatch):
    seen = []
    real = render.templates.get_template
    class Spy:
        def __init__(self, t): self.t = t
        def render(self, **kw): seen.append(self.t.render(**kw)); return seen[-1]
    monkeypatch.setattr(render.templates, "get_template", lambda n, *a: Spy(real(n)) if n == "invoice_pdf.html" else real(n, *a))
    inv = make(gst, item("10000", "18"), client_tax_id=OTHER)
    gst.send(inv["id"])
    assert all(x in seen[-1] for x in ("Tax Invoice", MINE, OTHER, "Karnataka (29)", "9983", "IGST", "₹1,800.00", "Authorised signatory"))
    setup(gst, email_shows_tax=True)
    gst.send(make(gst, item("10000", "18"), client_tax_id=OTHER, reverse_charge=True)["id"])
    assert "payable by the client under reverse charge" in seen[-1]
    sender.run_account(gst.account)
    first, second = (message_from_bytes(raw, policy=policy.default) for _, raw in smtp.messages)
    for kind in ("plain", "html"):
        assert "IGST" not in first.get_body((kind,)).get_content() and "IGST" in second.get_body((kind,)).get_content()
    token = gst.http.get(f"/api/invoices/{inv['id']}").json()["url"].rsplit("/", 1)[1]
    page = Client().get(f"/api/public/invoices/{token}").json()
    assert page["tax"]["parts"] == [{"name": "IGST", "amount": "1800.00"}] and page["total"] == "11800.00" and "am=11800.00" in page["upi_url"]
    gst.send(gst.invoice())
    assert "Tax Invoice" not in seen[-1] and "signatory" not in seen[-1]


def test_changed_gstin_stops_old_drafts_but_not_resends(gst, smtp):
    sent, draft = (make(gst, item("100", "18"), place_of_supply="27")["id"] for _ in range(2))
    assert gst.send(sent).status_code == 200
    sender.run_account(gst.account)
    setup(gst, gstin="", default_tax="tax")
    r = gst.send(draft)
    assert r.status_code == 409 and "GSTIN" in r.json()["message"]
    assert gst.send(sent).status_code == 200


# --- Old invoices --------------------------------------------------------------------------

def test_files_from_before_tax_still_work(tenant, smtp, monkeypatch):
    """Files that are already stored have no currency and no tax part."""
    real = render.snapshot
    monkeypatch.setattr(render, "snapshot", lambda b, i: {k: v for k, v in real(b, i).items() if k not in ("currency", "tax")})
    inv = tenant.invoice(price="1500.50")
    tenant.send(inv)
    sender.run_account(tenant.account)
    monkeypatch.undo()
    pdf = tenant.http.get(f"/api/invoices/{inv}/pdf").content
    assert tenant.send(inv).status_code == 200
    with system_session() as s:
        assert s.query(InvoiceFile).count() == 1 and "currency" not in s.query(InvoiceFile).one().snapshot
    monkeypatch.undo()
    page = tenant.http.get(f"/api/public/invoices/{tenant.http.get(f'/api/invoices/{inv}').json()['url'].rsplit('/', 1)[1]}").json()
    assert page["total"] == "1500.50" and "am=1500.50" in page["upi_url"] and "tax" not in page
    assert tenant.http.get(f"/api/invoices/{inv}/pdf").content == pdf


def _insert(c, table, values):
    """Fills the required columns that have no default with something plain."""
    for name, kind in c.execute(text("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = :t AND table_schema = 'public' "
                                     "AND is_nullable = 'NO' AND column_default IS NULL"), {"t": table}).all():
        plain = {"integer": 1, "bigint": 1, "boolean": False, "bytea": b"", "jsonb": "{}"}.get(kind, "2027-01-01" if "time" in kind or kind == "date" else "")
        values.setdefault(name, plain)
    c.execute(text(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})"), values)


def test_migration_keeps_old_invoices(monkeypatch):
    """Fill a database of the version before, upgrade it, and compare every old column."""
    from sqlalchemy import make_url
    url = make_url(OWNER)
    old = url.set(database=url.database + "_old")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", old.render_as_string(hide_password=False))
    settings.cache_clear()
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{old.database}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{old.database}"'))
        command.upgrade(Config("alembic.ini"), "0002")
        db = create_engine(old)
        with db.begin() as c:
            b, i = uuid4(), uuid4()
            c.execute(text("INSERT INTO businesses (id, name, contact_name, email, phone, address, upi_id, payment_link, invoice_prefix, "
                           "next_invoice_number, status, daily_limit) VALUES (:b,'Old','','o@example.org','','Pune','','','INV-',8,'active',200)"), {"b": b})
            c.execute(text("INSERT INTO invoices (id, business_id, number, status, payment_status, client_name, client_email, client_address, "
                           "issue_date, notes, total, public_token) VALUES (:i,:b,'A-LONG-NUMBER-FROM-BEFORE-0007','sent','unpaid','R','r@example.org','',"
                           "'2026-05-01','',361.50,'tok')"), {"i": i, "b": b})
            c.execute(text("INSERT INTO invoice_items (id, business_id, invoice_id, position, description, quantity, unit_price, amount) "
                           "VALUES (:x,:b,:i,0,'Lunch',3,120.50,361.50)"), {"x": uuid4(), "b": b, "i": i})
            c.execute(text("INSERT INTO invoice_files (id, business_id, invoice_id, sha256, snapshot, pdf) VALUES (:x,:b,:i,'h','{\"total\": \"361.50\"}','%PDF')"),
                      {"x": uuid4(), "b": b, "i": i})
            tables = ("businesses", "invoices", "invoice_items", "invoice_files")
            before = {t: dict(c.execute(text(f"SELECT * FROM {t}")).mappings().one()) for t in tables}
        command.upgrade(Config("alembic.ini"), "0004")
        with db.begin() as c:  # a sent email, to see that the step to proposals keeps it
            a, n, e = uuid4(), uuid4(), uuid4()
            account = {"id": a, "business_id": b, "label": "Mail"}
            _insert(c, "smtp_accounts", account)
            _insert(c, "batches", {"id": n, "business_id": b, "smtp_account_id": a})
            _insert(c, "sends", {"id": e, "business_id": b, "batch_id": n, "smtp_account_id": a, "invoice_id": i,
                                 "file_id": c.scalar(text("SELECT id FROM invoice_files")), "kind": "invoice", "status": "accepted", "to_email": "r@example.org"})
            sent = dict(c.execute(text("SELECT * FROM sends")).mappings().one())
        command.upgrade(Config("alembic.ini"), "head")
        with db.begin() as c:
            now_sent = dict(c.execute(text("SELECT * FROM sends")).mappings().one())
            assert {k: now_sent[k] for k in sent} == sent
            assert (now_sent["proposal_version_id"], now_sent["message"], now_sent["attach_pdf"]) == (None, "", False)
            after = {t: dict(c.execute(text(f"SELECT * FROM {t}")).mappings().one()) for t in tables}
        for t in tables:
            assert {k: after[t][k] for k in before[t]} == before[t]
        assert after["invoices"]["proposal_id"] is None and after["invoices"]["check_tax"] is False
        assert after["invoices"]["currency"] == "INR" and after["invoices"]["tax_kind"] == "" and after["invoices"]["taxable_total"] is None
        command.check(Config("alembic.ini"))  # the models and the migrations agree
        db.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{old.database}" WITH (FORCE)'))
        monkeypatch.undo()
        settings.cache_clear()
