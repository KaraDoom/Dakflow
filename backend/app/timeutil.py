import calendar
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")


def now() -> datetime:
    return datetime.now(timezone.utc)


def today():
    return now().astimezone(INDIA).date()


def day_start(moment: datetime | None = None) -> datetime:
    """Midnight in India for the given moment."""
    local = (moment or now()).astimezone(INDIA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def next_day_start(moment: datetime | None = None) -> datetime:
    return day_start(moment) + timedelta(days=1)


def add_months(moment: datetime, months: int) -> datetime:
    """Same day and time in India, `months` later. The 31st becomes the last day of a short month."""
    local = moment.astimezone(INDIA)
    index = local.month - 1 + months
    year, month = local.year + index // 12, index % 12 + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return local.replace(year=year, month=month, day=day)
