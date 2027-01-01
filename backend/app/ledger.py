"""Email counting.

1 email = 1 recipient accepted by the customer's SMTP server. Queuing holds one email,
acceptance turns the hold into a deduction, and failure releases it. Every step adds a row
to the ledger; nothing is ever edited. All changes happen while the business row is locked,
so two sends at the same moment cannot spend the same email.
"""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import limits
from .errors import Problem
from .models import Allowance, Business, LedgerEntry, Payment, Subscription
from .timeutil import add_months, now


def lock_business(s: Session, business_id: UUID) -> Business:
    return s.scalars(select(Business).where(Business.id == business_id)
                     .with_for_update().execution_options(populate_existing=True)).one()


def _entry(s, allowance: Allowance, kind, available=0, held=0, used=0, send_id=None, note=""):
    s.add(LedgerEntry(business_id=allowance.business_id, allowance_id=allowance.id, kind=kind,
                      available=available, held=held, used=used, send_id=send_id, note=note))
    s.flush()


def _available(s, allowance_id) -> int:
    return s.scalar(select(func.coalesce(func.sum(LedgerEntry.available), 0))
                    .where(LedgerEntry.allowance_id == allowance_id))


def active_subscription(s: Session, business_id: UUID, at=None) -> Subscription | None:
    at = at or now()
    return s.scalar(select(Subscription).where(
        Subscription.business_id == business_id, Subscription.starts_at <= at, Subscription.ends_at > at)
        .order_by(Subscription.starts_at.desc()).limit(1))


def refresh(s: Session, business_id: UUID, at=None) -> None:
    """Grant plan months that have started and expire what is left of the ones that ended.
    The business row must be locked."""
    at = at or now()
    subs = s.scalars(select(Subscription).where(
        Subscription.business_id == business_id, Subscription.starts_at <= at)).all()
    for sub in subs:
        have = set(s.scalars(select(Allowance.month_index).where(Allowance.subscription_id == sub.id)))
        for i in range(sub.months):
            start = add_months(sub.starts_at, i)
            if start > at or start >= sub.ends_at:
                break
            if i not in have:
                a = Allowance(business_id=business_id, kind="plan", granted=sub.monthly_emails,
                              subscription_id=sub.id, month_index=i, valid_from=start,
                              valid_to=min(add_months(sub.starts_at, i + 1), sub.ends_at))
                s.add(a)
                s.flush()
                _entry(s, a, "grant", available=a.granted, note=f"{sub.plan_name} plan, month {i + 1}")
    ended = s.scalars(
        select(Allowance).join(LedgerEntry, LedgerEntry.allowance_id == Allowance.id)
        .where(Allowance.business_id == business_id, Allowance.valid_to <= at)
        .group_by(Allowance.id).having(func.sum(LedgerEntry.available) > 0)).all()
    for a in ended:
        _entry(s, a, "expire", available=-_available(s, a.id), note="Unused plan emails expired")


def _usable(s, business_id, at) -> list[tuple[Allowance, int]]:
    """Allowances that can be spent now, plan emails first."""
    if not active_subscription(s, business_id, at):
        return []
    rows = s.execute(
        select(Allowance, func.sum(LedgerEntry.available))
        .join(LedgerEntry, LedgerEntry.allowance_id == Allowance.id)
        .where(Allowance.business_id == business_id, Allowance.valid_from <= at,
               (Allowance.valid_to.is_(None)) | (Allowance.valid_to > at))
        .group_by(Allowance.id)
        .order_by(Allowance.kind.desc(), Allowance.valid_from)).all()  # 'plan' sorts after 'extra'
    return [(a, n) for a, n in rows]


@dataclass
class Usage:
    plan_name: str | None
    plan_ends_at: object
    period_start: object
    period_end: object
    plan_granted: int
    plan_left: int
    extra_left: int
    held: int
    used: int  # accepted during this plan month

    @property
    def left(self):
        return self.plan_left + self.extra_left

    @property
    def percent(self) -> int:
        spent = self.used + self.held
        total = spent + self.left
        return spent * 100 // total if total else 100

    def as_dict(self):
        return {**self.__dict__, "left": self.left, "percent": self.percent,
                "warn": self.plan_name is not None and self.percent >= limits()["warn_percent"]}


def usage(s: Session, business_id: UUID, at=None) -> Usage:
    at = at or now()
    sub = active_subscription(s, business_id, at)
    usable = _usable(s, business_id, at)
    current = next((a for a, _ in usable if a.kind == "plan"), None)
    held = s.scalar(select(func.coalesce(func.sum(LedgerEntry.held), 0))
                    .where(LedgerEntry.business_id == business_id))
    used = 0
    if current:
        used = s.scalar(select(func.coalesce(func.sum(LedgerEntry.used), 0)).where(
            LedgerEntry.business_id == business_id, LedgerEntry.created_at >= current.valid_from))
    return Usage(
        plan_name=sub.plan_name if sub else None, plan_ends_at=sub.ends_at if sub else None,
        period_start=current.valid_from if current else None, period_end=current.valid_to if current else None,
        plan_granted=current.granted if current else 0,
        plan_left=sum(n for a, n in usable if a.kind == "plan"),
        extra_left=sum(n for a, n in usable if a.kind == "extra"), held=held, used=used)


def hold(s: Session, business_id: UUID, send_ids: list[UUID], at=None) -> None:
    """Hold one email for each send, or fail without holding any. The business must be locked."""
    at = at or now()
    refresh(s, business_id, at)
    usable = _usable(s, business_id, at)
    left = sum(n for _, n in usable)
    if not active_subscription(s, business_id, at):
        raise Problem("Your plan is not active, so emails cannot be sent. Contact us to renew it.", 409)
    if left < len(send_ids):
        raise Problem(f"You have {left} emails left, but this needs {len(send_ids)}. "
                      "Contact us to add extra emails or change your plan.", 409)
    queue = list(send_ids)
    for allowance, n in usable:
        take, queue = queue[:n], queue[n:]
        s.add_all(LedgerEntry(business_id=business_id, allowance_id=allowance.id, kind="hold",
                              available=-1, held=1, used=0, send_id=sid, note="") for sid in take)
    s.flush()


def settle(s: Session, business_id: UUID, send_id: UUID, accepted: bool, note="") -> None:
    """Turn a hold into a deduction or give it back. The business must be locked.
    Safe to call twice: the first outcome stands."""
    done = s.scalar(select(LedgerEntry.id).where(
        LedgerEntry.send_id == send_id, LedgerEntry.kind.in_(["deduct", "release"])))
    if done:
        return
    held = s.scalars(select(LedgerEntry).where(LedgerEntry.send_id == send_id, LedgerEntry.kind == "hold")).one()
    allowance = s.get_one(Allowance, held.allowance_id)
    if accepted:
        _entry(s, allowance, "deduct", held=-1, used=1, send_id=send_id, note=note)
    else:
        _entry(s, allowance, "release", available=1, held=-1, send_id=send_id, note=note)


def add_plan(s: Session, payment: Payment, plan: dict, start_now: bool) -> Subscription:
    """Activate a plan for a recorded payment. The business must be locked."""
    at = now()
    latest = s.scalar(select(Subscription).where(
        Subscription.business_id == payment.business_id, Subscription.ends_at > at)
        .order_by(Subscription.ends_at.desc()).limit(1))
    starts = at
    if latest and start_now:
        later = s.scalar(select(func.count()).select_from(Subscription).where(
            Subscription.business_id == payment.business_id, Subscription.starts_at > at))
        if later:
            raise Problem("A future plan is already booked, so a new plan cannot start now. "
                          "Choose to start it when the current one ends.", 409)
        refresh(s, payment.business_id, at)
        for a in s.scalars(select(Allowance).where(Allowance.subscription_id == latest.id, Allowance.valid_to > at)):
            a.valid_to = at
        latest.ends_at = at
        s.flush()
    elif latest:
        starts = latest.ends_at
    months = 12 if payment.interval == "yearly" else 1
    sub = Subscription(business_id=payment.business_id, payment_id=payment.id, plan_code=plan["code"],
                       plan_name=plan["name"], monthly_emails=plan["monthly_emails"], interval=payment.interval,
                       months=months, starts_at=starts, ends_at=add_months(starts, months))
    s.add(sub)
    s.flush()
    refresh(s, payment.business_id, at)
    return sub


def add_extra(s: Session, payment: Payment, emails: int) -> None:
    if not active_subscription(s, payment.business_id):
        raise Problem("Extra emails need an active plan. Record a plan payment first.", 409)
    a = Allowance(business_id=payment.business_id, kind="extra", granted=emails, payment_id=payment.id,
                  valid_from=now())
    s.add(a)
    s.flush()
    _entry(s, a, "grant", available=emails, note="Extra emails")


def undo_payment(s: Session, payment: Payment) -> None:
    """Take back what a payment gave. What was already sent stays counted. The business must be locked."""
    at, business_id = now(), payment.business_id
    refresh(s, business_id, at)
    payment.undone_at = at
    sub = s.scalar(select(Subscription).where(Subscription.payment_id == payment.id))
    for a in s.scalars(select(Allowance).where(Allowance.business_id == business_id, (Allowance.payment_id == payment.id)
                                               | (Allowance.subscription_id == (sub and sub.id)))):
        if a.valid_to is None or a.valid_to > at:
            a.valid_to = at
    if sub:
        ran = sub.starts_at <= at < sub.ends_at
        sub.starts_at, sub.ends_at = min(sub.starts_at, at), min(sub.ends_at, at)
        s.flush()
        if ran:
            _bring_back(s, sub, at)
        _close_gaps(s, business_id, at)
    s.flush()
    refresh(s, business_id, at)


def _paid(business_id):
    return (select(Subscription).join(Payment, Payment.id == Subscription.payment_id)
            .where(Subscription.business_id == business_id, Payment.undone_at.is_(None)))


def _bring_back(s, undone: Subscription, at) -> None:
    """A plan that the undone one had cut short goes on again, with the emails that were left."""
    old = s.scalar(_paid(undone.business_id).where(Subscription.ends_at == undone.starts_at, Subscription.id != undone.id)
                   .order_by(Subscription.starts_at.desc()).limit(1))
    if not old or add_months(old.starts_at, old.months) <= max(old.ends_at, at):
        return
    cut, old.ends_at = old.ends_at, add_months(old.starts_at, old.months)
    for a in s.scalars(select(Allowance).where(Allowance.subscription_id == old.id, Allowance.valid_to == cut)):
        a.valid_to = min(add_months(old.starts_at, a.month_index + 1), old.ends_at)
        expired = s.scalar(select(func.coalesce(func.sum(LedgerEntry.available), 0)).where(
            LedgerEntry.allowance_id == a.id, LedgerEntry.kind == "expire"))
        if expired:
            _entry(s, a, "grant", available=-expired, note=f"{old.plan_name} plan goes on")


def _close_gaps(s, business_id, at) -> None:
    """Plans that were booked for later start as soon as the one before them ends."""
    running = active_subscription(s, business_id, at)
    free = running.ends_at if running else at
    for x in s.scalars(_paid(business_id).where(Subscription.starts_at > at)
                       .order_by(Subscription.starts_at)).all():
        x.starts_at, x.ends_at = free, add_months(free, x.months)
        free = x.ends_at
    s.flush()
