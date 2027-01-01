from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Identity,
    Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint, func, literal_column, text,
)
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: TS, dict: JSONB, list: JSONB, str: Text, Decimal: Numeric(14, 2)}


def pk():
    return mapped_column(primary_key=True, default=uuid4)


def now_col():
    return mapped_column(TS, server_default=func.now())


def biz_fk(**kw):
    return mapped_column(ForeignKey("businesses.id"), index=True, **kw)


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[UUID] = pk()
    name: Mapped[str]
    contact_name: Mapped[str] = mapped_column(default="")
    email: Mapped[str]
    phone: Mapped[str] = mapped_column(default="")
    address: Mapped[str] = mapped_column(default="")
    upi_id: Mapped[str] = mapped_column(default="")
    payment_link: Mapped[str] = mapped_column(default="")
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    invoice_prefix: Mapped[str] = mapped_column(default="INV-")
    next_invoice_number: Mapped[int] = mapped_column(Integer, default=1)
    gstin: Mapped[str] = mapped_column(String(15), default="")
    state_code: Mapped[str] = mapped_column(String(2), default="")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    default_tax: Mapped[str] = mapped_column(String(3), default="tax")
    # For plain tax: what it is called, and the tax number of the business.
    tax_name: Mapped[str] = mapped_column(default="Tax")
    tax_number: Mapped[str] = mapped_column(default="")
    tax_invoice_prefix: Mapped[str] = mapped_column(String(4), default="GST/")
    email_shows_tax: Mapped[bool] = mapped_column(default=False)
    timezone: Mapped[str] = mapped_column(default="Asia/Kolkata", server_default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(20), default="active")
    features_off: Mapped[list] = mapped_column(default=list, server_default="[]")  # set by the admin, see FEATURES in common.py
    daily_limit: Mapped[int | None]  # set by the admin; empty means automatic, see pace.py
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        CheckConstraint("status in ('active','suspended','deleted')"),
        CheckConstraint("gstin = '' OR state_code = left(gstin, 2)", name="businesses_gstin_state"),
        CheckConstraint("default_tax = 'tax' OR (default_tax = 'gst' AND gstin <> '' AND currency = 'INR')",
                        name="businesses_default_tax"),
    )


class TaxCounter(Base):
    """The next GST tax invoice number of a business, for each financial year."""
    __tablename__ = "tax_counters"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    tax_year: Mapped[str] = mapped_column(String(5), primary_key=True)
    next_number: Mapped[int] = mapped_column(default=1)


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), unique=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    news: Mapped[bool] = mapped_column(default=True, server_default="true")  # wants news and offers from Clivoy
    created_at: Mapped[datetime] = now_col()


class Admin(Base):
    __tablename__ = "admins"
    id: Mapped[UUID] = pk()
    # Version 1 has exactly one super admin; the constraint enforces it.
    only_one: Mapped[bool] = mapped_column(Boolean, default=True, unique=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    totp_secret_enc: Mapped[str | None]
    totp_confirmed: Mapped[bool] = mapped_column(default=False)
    totp_last_step: Mapped[int] = mapped_column(BigInteger, default=0)
    __table_args__ = (CheckConstraint("only_one"),)


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    admin_id: Mapped[UUID | None] = mapped_column(ForeignKey("admins.id"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    admin_id: Mapped[UUID | None] = mapped_column(ForeignKey("admins.id"))
    two_step_done: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = now_col()


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[UUID] = pk()
    business_name: Mapped[str]
    contact_name: Mapped[str]
    email: Mapped[str]
    phone: Mapped[str]
    city: Mapped[str] = mapped_column(default="")
    website: Mapped[str] = mapped_column(default="")
    about: Mapped[str] = mapped_column(default="")
    email_provider: Mapped[str] = mapped_column(default="")
    plan_code: Mapped[str] = mapped_column(default="")
    gst_registered: Mapped[bool]
    status: Mapped[str] = mapped_column(String(20), default="new")
    notes: Mapped[str] = mapped_column(default="")
    business_id: Mapped[UUID | None] = mapped_column(ForeignKey("businesses.id"))
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (CheckConstraint("status in ('new','contacted','approved','rejected')"),)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    kind: Mapped[str] = mapped_column(String(20))
    plan_code: Mapped[str] = mapped_column(default="")
    interval: Mapped[str] = mapped_column(String(10), default="")
    amount: Mapped[Decimal]
    paid_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str]
    reference: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    undone_at: Mapped[datetime | None]  # the only part that can change, and only once
    __table_args__ = (CheckConstraint("kind in ('plan','extra','smtp_setup')"), CheckConstraint("amount >= 0"))


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    payment_id: Mapped[UUID] = mapped_column(ForeignKey("payments.id"))
    plan_code: Mapped[str]
    plan_name: Mapped[str]
    monthly_emails: Mapped[int]
    interval: Mapped[str] = mapped_column(String(10))
    months: Mapped[int]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]


class Allowance(Base):
    """A block of emails: one plan month, or one extra pack."""
    __tablename__ = "allowances"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    kind: Mapped[str] = mapped_column(String(10))
    granted: Mapped[int]
    subscription_id: Mapped[UUID | None] = mapped_column(ForeignKey("subscriptions.id"))
    month_index: Mapped[int | None]
    payment_id: Mapped[UUID | None] = mapped_column(ForeignKey("payments.id"))
    valid_from: Mapped[datetime]
    valid_to: Mapped[datetime | None]
    warned_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("kind in ('plan','extra')"),
        UniqueConstraint("subscription_id", "month_index"),
        UniqueConstraint("business_id", "id"),
    )


class LedgerEntry(Base):
    """Append-only history. Balances are the sums of these rows. A database trigger blocks changes."""
    __tablename__ = "ledger"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    business_id: Mapped[UUID] = biz_fk()
    allowance_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(10))
    available: Mapped[int]
    held: Mapped[int]
    used: Mapped[int]
    send_id: Mapped[UUID | None]
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "allowance_id"], ["allowances.business_id", "allowances.id"]),
        CheckConstraint("kind in ('grant','hold','deduct','release','expire')"),
        # One hold and one outcome per send, whatever is retried.
        Index("ledger_one_hold", "send_id", unique=True, postgresql_where=text("kind = 'hold'")),
        Index("ledger_one_outcome", "send_id", unique=True, postgresql_where=text("kind in ('deduct','release')")),
        Index("ledger_allowance", "allowance_id"),
    )


class SmtpAccount(Base):
    __tablename__ = "smtp_accounts"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    label: Mapped[str]
    from_name: Mapped[str]
    from_email: Mapped[str]
    host: Mapped[str]
    port: Mapped[int]
    security: Mapped[str] = mapped_column(String(10))
    username: Mapped[str]
    password_enc: Mapped[str]
    daily_limit: Mapped[int]  # the provider's limit, typed by the customer
    status: Mapped[str] = mapped_column(String(10), default="untested")
    status_detail: Mapped[str] = mapped_column(default="")
    tested_at: Mapped[datetime | None]
    spf: Mapped[str] = mapped_column(String(12), default="unchecked")
    dkim: Mapped[str] = mapped_column(String(12), default="unchecked")
    dmarc: Mapped[str] = mapped_column(String(12), default="unchecked")
    checked_at: Mapped[datetime | None]
    check_token: Mapped[str] = mapped_column(default="")
    check_waiting: Mapped[bool] = mapped_column(default=False)
    check_sent_at: Mapped[datetime | None]
    check_problem: Mapped[str] = mapped_column(default="")
    dns_fixes: Mapped[list] = mapped_column(default=list)
    last_send_at: Mapped[datetime | None]
    next_send_at: Mapped[datetime | None]  # reminders do not wait for this
    warm_step: Mapped[int] = mapped_column(default=0)
    warm_since: Mapped[datetime] = now_col()
    paused_until: Mapped[datetime | None]
    pause_reason: Mapped[str] = mapped_column(default="")
    imap_host: Mapped[str] = mapped_column(default="")
    imap_port: Mapped[int] = mapped_column(default=993)
    imap_username: Mapped[str] = mapped_column(default="")
    imap_password_enc: Mapped[str] = mapped_column(default="")
    imap_status: Mapped[str] = mapped_column(String(10), default="off")
    imap_detail: Mapped[str] = mapped_column(default="")
    imap_uidvalidity: Mapped[int] = mapped_column(BigInteger, default=0)
    imap_last_uid: Mapped[int] = mapped_column(BigInteger, default=0)
    imap_since: Mapped[datetime | None]  # bounces are known from this moment
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "id"),)


# The database checks these too, so a mistake in the code cannot save a wrong tax invoice.
INVOICE_TAX_RULES = {
    "invoices_tax_kind": "tax_kind in ('','tax','gst')",
    "invoices_tax_number_length": "tax_kind <> 'gst' OR char_length(number) <= 16",
    "invoices_gst_details": "tax_kind <> 'gst' OR (currency = 'INR' AND tax_year <> '' AND char_length(seller_tax_id) = 15 "
                            "AND seller_state <> '' AND place_of_supply <> '')",
    "invoices_tax_sum": "CASE WHEN tax_kind = '' THEN num_nonnulls(taxable_total, cgst_total, sgst_total, igst_total, other_tax_total) = 0 "
                        "ELSE num_nulls(taxable_total, cgst_total, sgst_total, igst_total, other_tax_total) = 0 "
                        "AND cgst_total = sgst_total AND (cgst_total = 0 OR igst_total = 0) "
                        "AND total = taxable_total + CASE WHEN reverse_charge THEN 0 "
                        "ELSE cgst_total + sgst_total + igst_total + other_tax_total END END",
}


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    number: Mapped[str]
    status: Mapped[str] = mapped_column(String(10), default="draft")
    payment_status: Mapped[str] = mapped_column(String(10), default="unpaid")
    paid_on: Mapped[date | None] = mapped_column(Date)
    client_name: Mapped[str]
    client_email: Mapped[str]
    client_address: Mapped[str] = mapped_column(default="")
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(default="")
    total: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    # Tax. All of it stays empty on an invoice without tax. The seller's details are kept from when it was saved.
    tax_kind: Mapped[str] = mapped_column(String(3), default="")
    tax_name: Mapped[str] = mapped_column(default="")
    tax_year: Mapped[str] = mapped_column(String(5), default="")
    seller_tax_id: Mapped[str] = mapped_column(default="")
    seller_state: Mapped[str] = mapped_column(String(2), default="")
    client_tax_id: Mapped[str] = mapped_column(default="")
    place_of_supply: Mapped[str] = mapped_column(String(2), default="")
    reverse_charge: Mapped[bool] = mapped_column(default=False)
    prices_include_tax: Mapped[bool] = mapped_column(default=False)
    taxable_total: Mapped[Decimal | None]
    cgst_total: Mapped[Decimal | None]
    sgst_total: Mapped[Decimal | None]
    igst_total: Mapped[Decimal | None]
    other_tax_total: Mapped[Decimal | None]
    # Made from an accepted proposal. An uploaded PDF has no tax details, so the business must check the tax first.
    proposal_id: Mapped[UUID | None]
    check_tax: Mapped[bool] = mapped_column(default=False)
    public_token: Mapped[str] = mapped_column(unique=True)
    taken_down_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = now_col()
    items: Mapped[list["InvoiceItem"]] = relationship(
        order_by="InvoiceItem.position", cascade="all, delete-orphan", lazy="selectin")
    __table_args__ = (
        UniqueConstraint("business_id", "number"),
        UniqueConstraint("business_id", "id"),
        ForeignKeyConstraint(["business_id", "proposal_id"], ["proposals.business_id", "proposals.id"]),
        # One accepted proposal can never make two invoices.
        UniqueConstraint("proposal_id", name="invoices_one_per_proposal"),
        CheckConstraint("status in ('draft','queued','sent','failed','unknown')"),
        CheckConstraint("payment_status in ('unpaid','paid')"),
        CheckConstraint("total >= 0"),
        *(CheckConstraint(rule, name=name) for name, rule in INVOICE_TAX_RULES.items()),
        Index("invoices_tax_number", "business_id", "tax_year", "number", unique=True,
              postgresql_where=text("tax_kind = 'gst'")),
    )


class InvoiceItem(Base):
    __tablename__ = "invoice_items"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    invoice_id: Mapped[UUID]
    position: Mapped[int]
    description: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal]
    amount: Mapped[Decimal]  # quantity × price, as typed
    hsn: Mapped[str] = mapped_column(String(8), default="")
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    taxable: Mapped[Decimal | None]
    cgst: Mapped[Decimal | None]
    sgst: Mapped[Decimal | None]
    igst: Mapped[Decimal | None]
    other_tax: Mapped[Decimal | None]
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "invoice_id"], ["invoices.business_id", "invoices.id"], ondelete="CASCADE"),
        Index("invoice_items_invoice", "invoice_id"),
    )


class InvoiceFile(Base):
    """The exact PDF and details that were sent. Never changed after creation."""
    __tablename__ = "invoice_files"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    invoice_id: Mapped[UUID]
    sha256: Mapped[str]
    snapshot: Mapped[dict]
    pdf: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "invoice_id"], ["invoices.business_id", "invoices.id"], ondelete="CASCADE"),
        UniqueConstraint("business_id", "id"),
        Index("invoice_files_invoice", "invoice_id"),
    )


class Batch(Base):
    __tablename__ = "batches"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    smtp_account_id: Mapped[UUID]
    size: Mapped[int]
    paused_reason: Mapped[str] = mapped_column(default="")
    bounce_override: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "smtp_account_id"], ["smtp_accounts.business_id", "smtp_accounts.id"]),
        UniqueConstraint("business_id", "id"),
    )


class Send(Base):
    """One recipient. `accepted` means the SMTP server took it, not that it was delivered."""
    __tablename__ = "sends"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    batch_id: Mapped[UUID]
    smtp_account_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(12), default="invoice")
    invoice_id: Mapped[UUID | None]
    file_id: Mapped[UUID | None]
    appointment_id: Mapped[UUID | None]
    invitation_id: Mapped[UUID | None]
    proposal_version_id: Mapped[UUID | None]
    mailing_id: Mapped[UUID | None]
    remind_minutes: Mapped[int | None]  # for a reminder: how long before the appointment
    message: Mapped[str] = mapped_column(default="")  # what the business wrote above the button of a proposal email
    attach_pdf: Mapped[bool] = mapped_column(default=False)
    to_email: Mapped[str]
    status: Mapped[str] = mapped_column(String(10), default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    not_before: Mapped[datetime | None]
    claimed_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    server_code: Mapped[int | None]
    server_response: Mapped[str] = mapped_column(default="")
    message_id: Mapped[str] = mapped_column(unique=True)
    rejected_address: Mapped[bool] = mapped_column(default=False)
    bounced_at: Mapped[datetime | None]
    bounce_kind: Mapped[str] = mapped_column(String(10), default="")
    bounce_detail: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "batch_id"], ["batches.business_id", "batches.id"]),
        ForeignKeyConstraint(["business_id", "smtp_account_id"], ["smtp_accounts.business_id", "smtp_accounts.id"]),
        ForeignKeyConstraint(["business_id", "invoice_id"], ["invoices.business_id", "invoices.id"]),
        ForeignKeyConstraint(["business_id", "file_id"], ["invoice_files.business_id", "invoice_files.id"]),
        ForeignKeyConstraint(["business_id", "appointment_id"], ["appointments.business_id", "appointments.id"]),
        ForeignKeyConstraint(["business_id", "invitation_id"], ["invitations.business_id", "invitations.id"]),
        ForeignKeyConstraint(["business_id", "proposal_version_id"], ["proposal_versions.business_id", "proposal_versions.id"]),
        ForeignKeyConstraint(["business_id", "mailing_id"], ["mailings.business_id", "mailings.id"]),
        CheckConstraint("status in ('queued','sending','accepted','failed','unknown','cancelled')", name="sends_status"),
        CheckConstraint("kind in ('invoice','booking','asked','declined','change','cancel','reminder','kept','invitation','event_remind',"
                        "'event_change','event_cancel','event_place','proposal','mailing','meet')", name="sends_kind"),
        CheckConstraint("num_nonnulls(invoice_id, appointment_id, invitation_id, proposal_version_id, mailing_id) = 1 "
                        "AND (invoice_id IS NULL) = (file_id IS NULL)", name="sends_subject"),
        # Each person gets each reminder of an appointment once, and has one open invitation.
        Index("sends_one_reminder", "appointment_id", "to_email", "remind_minutes", unique=True,
              postgresql_where=text("kind = 'reminder' and status <> 'cancelled'")),
        Index("sends_one_invitation", "invitation_id", "to_email", unique=True,
              postgresql_where=text("kind = 'invitation' and status in ('queued','sending','unknown','accepted') and bounced_at is null")),
        Index("sends_one_mailing", "mailing_id", "to_email", unique=True,
              postgresql_where=text("status in ('queued','sending','unknown','accepted') and bounced_at is null")),
        # An invoice cannot be queued twice at once, even from two browser tabs.
        Index("sends_one_open", "invoice_id", unique=True,
              postgresql_where=text("status in ('queued','sending','unknown')")),
        Index("sends_one_open_proposal", "proposal_version_id", unique=True,
              postgresql_where=text("status in ('queued','sending','unknown')")),
        Index("sends_queue", "smtp_account_id", "status", "created_at"),
        Index("sends_day", "business_id", "claimed_at"),
        Index("sends_batch", "batch_id"),
    )
    proposal_version: Mapped["ProposalVersion | None"] = relationship(viewonly=True)


class Calendar(Base):
    """One per business."""
    __tablename__ = "calendars"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    public_token: Mapped[str] = mapped_column(unique=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    smtp_account_id: Mapped[UUID | None]
    # Seven lists, Monday first, each with [from, to] pairs such as ["10:00", "18:00"].
    hours: Mapped[list]
    taken_down_at: Mapped[datetime | None]
    # The booking page. The slug is the readable name in its address.
    slug: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str] = mapped_column(default="")
    intro: Mapped[str] = mapped_column(default="")
    color: Mapped[str] = mapped_column(String(7), default="")
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    notify: Mapped[bool] = mapped_column(default=True)  # email the business when a client books, moves or cancels
    business: Mapped[Business] = relationship(viewonly=True)

    @property
    def timezone(self) -> str:
        return self.business.timezone

    __table_args__ = (
        ForeignKeyConstraint(["business_id", "smtp_account_id"], ["smtp_accounts.business_id", "smtp_accounts.id"]),
    )


class Service(Base):
    """What clients can book. The screens call it a meeting type."""
    __tablename__ = "services"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    name: Mapped[str]
    minutes: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)
    slug: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    # How to meet, in the order clients see them. See Way in scheduling.py.
    ways: Mapped[list] = mapped_column(default=lambda: [{"kind": "in_person"}])
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    show_payment: Mapped[bool] = mapped_column(default=False)
    listed: Mapped[bool] = mapped_column(default=True)  # on the booking page; otherwise only with its own link
    # Empty means the usual: the hours of the calendar, and the limits in plans.json.
    hours: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    step_minutes: Mapped[int | None]
    notice_minutes: Mapped[int | None]
    days_ahead: Mapped[int | None]
    per_day: Mapped[int | None]
    gap_minutes: Mapped[int] = mapped_column(default=0)
    needs_approval: Mapped[bool] = mapped_column(default=False)
    client_moves: Mapped[bool] = mapped_column(default=False)  # without waiting for the business
    change_minutes: Mapped[int] = mapped_column(default=0)  # how long before the start clients can still change it
    questions: Mapped[list] = mapped_column(default=list)
    reminders: Mapped[list] = mapped_column(default=lambda: [1440])
    after_url: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "id"), UniqueConstraint("business_id", "slug"), CheckConstraint("minutes between 5 and 720"))


class BlockedDate(Base):
    __tablename__ = "blocked_dates"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    note: Mapped[str] = mapped_column(default="")
    hours: Mapped[list] = mapped_column(default=list, server_default="[]")  # special hours for this day; none means closed


class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    service_id: Mapped[UUID]
    service_name: Mapped[str]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    client_name: Mapped[str]
    client_email: Mapped[str]
    client_phone: Mapped[str] = mapped_column(default="")
    note: Mapped[str] = mapped_column(default="")
    source: Mapped[str] = mapped_column(String(6))
    status: Mapped[str] = mapped_column(String(10), default="booked")
    requested_start: Mapped[datetime | None]
    sequence: Mapped[int] = mapped_column(default=0)
    email_problem: Mapped[str] = mapped_column(default="")
    way: Mapped[dict] = mapped_column(default=lambda: {"kind": "in_person"})  # how to meet, as it was when booked
    guests: Mapped[list] = mapped_column(default=list)  # more people, added by the business: name and email
    answers: Mapped[list] = mapped_column(default=list)
    client_zone: Mapped[str] = mapped_column(default="")
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    reminders: Mapped[list] = mapped_column(default=lambda: [1440])
    message: Mapped[str] = mapped_column(default="")  # what the business wrote about its last change
    proposal_id: Mapped[UUID | None]  # booked with the button on this proposal
    public_token: Mapped[str] = mapped_column(unique=True)
    taken_down_at: Mapped[datetime | None]
    # Its events in connected accounts, and when a worker should next bring them in line. See outside.py.
    outside: Mapped[dict] = mapped_column(default=dict)
    sync_at: Mapped[datetime | None]
    sync_tries: Mapped[int] = mapped_column(default=0)
    sync_problem: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        ForeignKeyConstraint(["business_id", "proposal_id"], ["proposals.business_id", "proposals.id"]),
        Index("appointments_proposal", "proposal_id"),
        Index("appointments_to_sync", "sync_at", postgresql_where=text("sync_at is not null")),
        ForeignKeyConstraint(["business_id", "service_id"], ["services.business_id", "services.id"]),
        CheckConstraint("status in ('pending','booked','confirmed','cancelled')"),
        CheckConstraint("source in ('link','form','csv')"),
        CheckConstraint("ends_at > starts_at"),
        # The database itself refuses two appointments at the same time in one calendar.
        ExcludeConstraint(("business_id", "="), (func.tstzrange(literal_column("starts_at"), literal_column("ends_at")), "&&"),
                          where=text("status <> 'cancelled'"), using="gist", name="appointments_no_overlap"),
    )


class Connection(Base):
    """An account of the business at Google, Microsoft or Zoom. The keys are stored encrypted."""
    __tablename__ = "connections"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(9), primary_key=True)
    account: Mapped[str]
    refresh_enc: Mapped[str]
    access_enc: Mapped[str]
    expires_at: Mapped[datetime]
    use_busy: Mapped[bool] = mapped_column(default=True)
    add_events: Mapped[bool] = mapped_column(default=True)
    busy: Mapped[list] = mapped_column(default=list)  # start and end only, never what the event is about
    busy_at: Mapped[datetime | None]
    problem: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (CheckConstraint("provider in ('google','microsoft','zoom')"),)


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    title: Mapped[str]
    starts_at: Mapped[datetime]
    # The zone it was made in. A later change in Settings does not change what guests see.
    timezone: Mapped[str] = mapped_column(default="Asia/Kolkata", server_default="Asia/Kolkata")
    ends_at: Mapped[datetime | None]
    mode: Mapped[str] = mapped_column(String(9), default="in_person")
    place: Mapped[str]
    link: Mapped[str] = mapped_column(default="")  # only for guests who say yes or maybe, and in emails to them
    phone: Mapped[str] = mapped_column(default="")
    message: Mapped[str] = mapped_column(default="")
    reply_by: Mapped[datetime | None]
    capacity: Mapped[int | None]
    waiting_list: Mapped[bool] = mapped_column(default=False)
    questions: Mapped[list] = mapped_column(default=list)
    color: Mapped[str] = mapped_column(String(7), default="")
    layout: Mapped[str] = mapped_column(String(7), default="classic")
    reminders: Mapped[list] = mapped_column(default=list)  # minutes before the start
    reminded: Mapped[list] = mapped_column(default=list)
    remind_from: Mapped[UUID | None]  # the email account for the reminders
    remind_problem: Mapped[str] = mapped_column(default="")
    sequence: Mapped[int] = mapped_column(default=0)
    changed: Mapped[bool] = mapped_column(default=False)  # the guests were not told yet
    cancelled_at: Mapped[datetime | None]
    image: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    rsvp_open: Mapped[bool] = mapped_column(default=True)
    public_token: Mapped[str] = mapped_column(unique=True)
    taken_down_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "id"), CheckConstraint("mode in ('in_person','video','phone','both')"),
                      CheckConstraint("layout in ('classic','side','bold')"), CheckConstraint("ends_at > starts_at"),
                      ForeignKeyConstraint(["business_id", "remind_from"], ["smtp_accounts.business_id", "smtp_accounts.id"]))


class Mailing(Base):
    """One email that goes to many people, each in an email of their own."""
    __tablename__ = "mailings"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    subject: Mapped[str]
    body: Mapped[str]
    url: Mapped[str] = mapped_column(default="")  # the button, only in an invitation to book a meeting
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "id"),)


class Rsvp(Base):
    __tablename__ = "rsvps"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    invitation_id: Mapped[UUID]
    name: Mapped[str]
    contact: Mapped[str]
    answer: Mapped[str] = mapped_column(String(5))
    guests: Mapped[int]
    waiting: Mapped[bool] = mapped_column(default=False)  # yes, but the event was full
    answers: Mapped[list] = mapped_column(default=list)
    updated_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "invitation_id"], ["invitations.business_id", "invitations.id"], ondelete="CASCADE"),
        UniqueConstraint("invitation_id", "contact"),
        CheckConstraint("answer in ('yes','no','maybe')"), CheckConstraint("guests between 0 and 50"),
    )


class Proposal(Base):
    """What all versions of one proposal share."""
    __tablename__ = "proposals"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    source: Mapped[str] = mapped_column(String(4))
    # Why the draft invoice could not be made when the client accepted.
    invoice_problem: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "id"), CheckConstraint("source in ('form','pdf')"))


class ProposalVersion(Base):
    """One version, with its own private link. `content` is what was typed, in the form of an invoice. Sending
    makes `snapshot` and `pdf`, which are what the client sees and never follow later changes in Settings."""
    __tablename__ = "proposal_versions"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    proposal_id: Mapped[UUID]
    number: Mapped[int]
    status: Mapped[str] = mapped_column(String(8), default="draft")
    title: Mapped[str]
    client_name: Mapped[str]
    client_email: Mapped[str]
    total: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3))
    expires_on: Mapped[date] = mapped_column(Date)
    expires_at: Mapped[datetime | None]  # the end of that day, worked out when it is sent
    content: Mapped[dict]
    snapshot: Mapped[dict | None]
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    sha256: Mapped[str] = mapped_column(default="")
    answered_at: Mapped[datetime | None]
    answer_name: Mapped[str] = mapped_column(default="")
    answer_reason: Mapped[str] = mapped_column(default="")
    public_token: Mapped[str] = mapped_column(unique=True)
    taken_down_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "proposal_id"], ["proposals.business_id", "proposals.id"], ondelete="CASCADE"),
        UniqueConstraint("business_id", "id"),
        UniqueConstraint("proposal_id", "number"),
        CheckConstraint("status in ('draft','sent','accepted','declined')", name="proposal_versions_status"),
        CheckConstraint("(status in ('accepted','declined')) = (answered_at IS NOT NULL)", name="proposal_versions_answer"),
        CheckConstraint("status = 'draft' OR (snapshot IS NOT NULL AND pdf IS NOT NULL AND expires_at IS NOT NULL)",
                        name="proposal_versions_copy"),
        CheckConstraint("total >= 0"),
        Index("proposal_versions_one_accepted", "proposal_id", unique=True, postgresql_where=text("status = 'accepted'")),
    )


class ProposalPage(Base):
    """A picture of one page of an uploaded PDF, because many phones cannot show a PDF inside a web page."""
    __tablename__ = "proposal_pages"
    version_id: Mapped[UUID] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    business_id: Mapped[UUID] = biz_fk()
    width: Mapped[int]
    height: Mapped[int]
    image: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    __table_args__ = (
        ForeignKeyConstraint(["business_id", "version_id"], ["proposal_versions.business_id", "proposal_versions.id"], ondelete="CASCADE"),
    )


class Suppression(Base):
    __tablename__ = "suppressions"
    id: Mapped[UUID] = pk()
    business_id: Mapped[UUID] = biz_fk()
    email: Mapped[str]
    reason: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = now_col()
    __table_args__ = (UniqueConstraint("business_id", "email"), CheckConstraint("reason in ('hard_bounce','opt_out')"))


class RequestKey(Base):
    """Remembers the result of a button press, so a double-click or retry returns the first result."""
    __tablename__ = "request_keys"
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    result: Mapped[dict]
    created_at: Mapped[datetime] = now_col()


class AbuseReport(Base):
    __tablename__ = "abuse_reports"
    id: Mapped[UUID] = pk()
    page_url: Mapped[str]
    # What the address points to: invoice, appointment, invitation or booking. Empty if not recognised.
    target_kind: Mapped[str] = mapped_column(String(12), default="")
    target_id: Mapped[UUID | None]
    business_id: Mapped[UUID | None] = mapped_column(ForeignKey("businesses.id"))
    reason: Mapped[str]
    details: Mapped[str] = mapped_column(default="")
    reporter_email: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = now_col()


class Control(Base):
    __tablename__ = "controls"
    id: Mapped[int] = mapped_column(primary_key=True)
    stop_all: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (CheckConstraint("id = 1"),)


class CompanyDetails(Base):
    """The details of the company that runs Clivoy that the admin changed. The rest come from frontend/company.json."""
    __tablename__ = "company_details"
    id: Mapped[int] = mapped_column(primary_key=True)
    details: Mapped[dict]
    __table_args__ = (CheckConstraint("id = 1"),)


class PriceSettings(Base):
    """The prices the admin changed. The rest come from settings/plans.json. See prices.py."""
    __tablename__ = "price_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    changes: Mapped[dict]
    __table_args__ = (CheckConstraint("id = 1"),)


class Announcement(Base):
    """One email from Clivoy to all its customers. See announce.py."""
    __tablename__ = "announcements"
    id: Mapped[UUID] = pk()
    subject: Mapped[str]
    message: Mapped[str]
    news: Mapped[bool]  # news and offers can be stopped by the customer; notices about the service go to everyone
    paused_reason: Mapped[str] = mapped_column(default="", server_default="")
    created_at: Mapped[datetime] = now_col()


class AnnouncementSend(Base):
    __tablename__ = "announcement_sends"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    announcement_id: Mapped[UUID] = mapped_column(ForeignKey("announcements.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_email: Mapped[str]
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    detail: Mapped[str] = mapped_column(default="", server_default="")
    at: Mapped[datetime | None]
    __table_args__ = (UniqueConstraint("announcement_id", "user_id"),
                      CheckConstraint("status in ('queued','sending','accepted','failed','unknown','skipped','cancelled')"))


class ServiceSettings(Base):
    """What the admin set up in the admin panel, encrypted. See services.py."""
    __tablename__ = "service_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    values_enc: Mapped[str] = mapped_column(default="", server_default="")
    mail_problem: Mapped[str] = mapped_column(default="", server_default="")  # why Clivoy's own last email failed
    mail_problem_at: Mapped[datetime | None]
    __table_args__ = (CheckConstraint("id = 1"),)


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    actor: Mapped[str] = mapped_column(String(20))
    business_id: Mapped[UUID | None] = mapped_column(ForeignKey("businesses.id"))
    action: Mapped[str]
    detail: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = now_col()


# Tables whose rows belong to one business, and the column that says which.
TENANT_TABLES = {
    "businesses": "id", "payments": "business_id", "subscriptions": "business_id", "allowances": "business_id",
    "ledger": "business_id", "smtp_accounts": "business_id", "invoices": "business_id",
    "invoice_items": "business_id", "invoice_files": "business_id", "batches": "business_id", "sends": "business_id",
    "suppressions": "business_id", "request_keys": "business_id",
    "calendars": "business_id", "services": "business_id", "blocked_dates": "business_id", "appointments": "business_id",
    "invitations": "business_id", "mailings": "business_id", "rsvps": "business_id", "tax_counters": "business_id",
    "connections": "business_id", "proposals": "business_id", "proposal_versions": "business_id", "proposal_pages": "business_id",
}
# Tables a customer session must never read.
SYSTEM_TABLES = ["users", "admins", "auth_tokens", "sessions", "applications", "abuse_reports", "activity", "company_details",
                 "service_settings", "price_settings", "announcements", "announcement_sends"]
