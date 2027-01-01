"""Dates and times. Daily limits, plan months, the admin panel and the Indian tax year use India time.
Everything a business shows its clients uses the time zone of that business."""
import calendar
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from importlib.resources import files
from zoneinfo import ZoneInfo

from .errors import Problem

HOME = "Asia/Kolkata"
INDIA = ZoneInfo(HOME)
SKIPPED = "The clocks go forward on that day, so this time does not exist. Choose another time."


@lru_cache
def zones() -> tuple[list[str], dict[str, str]]:
    """The zones to choose from, and the older names that some browsers still use for them."""
    folder = files("tzdata") / "zoneinfo"
    rows = [x.split("\t") for x in (folder / "zone.tab").read_text().splitlines() if not x.startswith("#")]
    names = {"UTC", *(x[2] for x in rows)}
    links = [x.split() for x in (folder / "tzdata.zi").read_text().splitlines() if x.startswith("L ")]
    same = {"Etc/UTC": "UTC", "Etc/GMT": "UTC"}
    old = {name: same.get(target, target) for _, target, name in links if name not in names} | same
    return sorted(names), {name: target for name, target in old.items() if target in names}


def read_zone(name: str) -> str:
    names, old = zones()
    name = old.get(name, name)
    if name not in names:
        raise ValueError("Choose a time zone from the list")
    return name


def zone_label(zone: str, moment: datetime) -> str:
    """India time, or New York time, GMT-5. The difference is the one of that day. lib/format.ts has the same."""
    if zone in (HOME, "UTC"):
        return "India time" if zone == HOME else "UTC"
    minutes = int(moment.astimezone(ZoneInfo(zone)).utcoffset().total_seconds() // 60)
    hours, rest = divmod(abs(minutes), 60)
    offset = f"{'+' if minutes > 0 else '-'}{hours}{f':{rest:02}' if rest else ''}" if minutes else ""
    return f"{zone.split('/')[-1].replace('_', ' ')} time, GMT{offset}"


def moment_of(day: date, clock: time, zone: str) -> datetime:
    """The moment when clocks in the zone show this. In UTC, because adding minutes to a local time is wrong
    on a night when the clocks change."""
    local = datetime.combine(day, clock, ZoneInfo(zone))
    moment = local.astimezone(timezone.utc)
    if moment.astimezone(local.tzinfo).replace(tzinfo=None) != local.replace(tzinfo=None):
        raise Problem(SKIPPED)
    return moment


def day_end(day: date, zone: str) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(), ZoneInfo(zone))


def now() -> datetime:
    return datetime.now(timezone.utc)


def today(zone: str = HOME) -> date:
    return now().astimezone(ZoneInfo(zone)).date()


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
