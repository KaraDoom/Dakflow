"""How many emails an address may send in a day, and how that number grows.

Three numbers apply. The provider's own limit is typed by the customer and is never passed. An
address whose SPF, DKIM and DMARC do not all pass has a small fixed limit. After that the limit
climbs in steps while bounces stay low. A fixed number from the admin replaces both of these.
"""
from collections import Counter
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from . import activity, ledger
from .config import limits
from .db import system_session
from .models import Business, Send, SmtpAccount
from .providers import is_free
from .timeutil import INDIA, now

SETTLED = timedelta(hours=24)  # bounces can take this long to come back
MEMORY = timedelta(days=30)


def verified(a: SmtpAccount) -> bool:
    return a.spf == a.dkim == a.dmarc == "pass"


def _step(a: SmtpAccount, step: int) -> int:
    steps = limits()["warmup_daily_emails"]
    number = steps[max(0, min(step, len(steps) - 1))]
    return min(number, limits()["free_address_daily_emails"]) if is_free(a.from_email) else number


def account_limit(biz: Business, a: SmtpAccount) -> int:
    """The most this address may send in a day. Reminders may pass it, up to the provider's limit."""
    if biz.daily_limit is not None:
        return min(biz.daily_limit, a.daily_limit)
    return min(_step(a, a.warm_step) if verified(a) else limits()["unverified_daily_emails"], a.daily_limit)


def _total(biz: Business, accounts: list[SmtpAccount]) -> int:
    if biz.daily_limit is not None:
        return biz.daily_limit
    # The best address, not the sum: connecting many new addresses must not add up to a large number.
    return max((account_limit(biz, a) for a in accounts), default=limits()["unverified_daily_emails"])


def business_limits(s, businesses: list[Business]) -> dict[UUID, int]:
    rows = {b.id: [] for b in businesses}
    for a in s.scalars(select(SmtpAccount).where(SmtpAccount.business_id.in_(rows), SmtpAccount.deleted_at.is_(None))):
        rows[a.business_id].append(a)
    return {b.id: _total(b, rows[b.id]) for b in businesses}


def business_limit(s, biz: Business) -> int:
    return business_limits(s, [biz])[biz.id]


def _review(s, biz: Business, a: SmtpAccount) -> None:
    at, rules = now(), limits()
    # Bounces are only known from the day the bounce inbox was first read.
    since = max(a.warm_since, at - MEMORY)
    sends = s.scalars(select(Send).where(
        Send.smtp_account_id == a.id, Send.claimed_at >= since, Send.status.in_(["accepted", "failed"]))).all()

    def bounce_rate(rows) -> tuple[int, float]:
        bad = sum(bool(x.bounced_at or x.rejected_address) for x in rows)
        total = sum(x.status == "accepted" or x.rejected_address for x in rows)
        return total, bad * 100 / total if total else 0

    total, rate = bounce_rate(sends)
    if total >= rules["warmup_min_emails"] and rate > rules["bounce_pause_percent"]:
        if a.warm_step > 0:
            a.warm_step, a.warm_since = a.warm_step - 1, at
            activity.record(s, "system", "Daily limit lowered",
                            f"{a.from_email}: {account_limit(biz, a)} a day, because {rate:.0f}% of emails bounced", biz.id)
        return
    if a.imap_status != "ok" or not a.imap_since:
        return
    limit = account_limit(biz, a)
    if min(_step(a, a.warm_step + 1), a.daily_limit) <= limit:
        return
    settled = [x for x in sends if x.claimed_at >= a.imap_since and x.claimed_at <= at - SETTLED]
    days = Counter(x.claimed_at.astimezone(INDIA).date() for x in settled if x.status == "accepted")
    busy = sum(n * 2 >= limit for n in days.values())
    total, settled_rate = bounce_rate(settled)
    if (busy >= rules["warmup_busy_days"] and total >= rules["warmup_min_emails"]
            and max(rate, settled_rate) < rules["warmup_bounce_percent"]):
        a.warm_step, a.warm_since = a.warm_step + 1, at
        activity.record(s, "system", "Daily limit raised", f"{a.from_email}: {account_limit(biz, a)} a day", biz.id)


def review_limits() -> None:
    """Move each address up or down one step, if its last days say so. Safe to run at any time."""
    with system_session() as s:
        ids = s.execute(select(SmtpAccount.id, SmtpAccount.business_id).join(Business, Business.id == SmtpAccount.business_id).where(
            SmtpAccount.deleted_at.is_(None), Business.status == "active", Business.daily_limit.is_(None))).all()
        for account_id, business_id in ids:
            biz = ledger.lock_business(s, business_id)
            a = s.scalars(select(SmtpAccount).where(SmtpAccount.id == account_id).with_for_update()
                          .execution_options(populate_existing=True)).one()
            if biz.daily_limit is None and not a.deleted_at and verified(a):
                _review(s, biz, a)
            s.commit()
