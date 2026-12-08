"""ISO week helpers. A week is written like '2026-W48' (Monday to Sunday)."""
import datetime as dt
import re

_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")


def week_bounds(week):
    """Return (monday, next_monday) for an ISO week string; raise ValueError if invalid."""
    m = _WEEK.match(week or "")
    if not m:
        raise ValueError("week must look like 2026-W48")
    year, num = int(m.group(1)), int(m.group(2))
    try:
        monday = dt.date.fromisocalendar(year, num, 1)
    except ValueError:
        raise ValueError(f"{week} is not a valid ISO week") from None
    return monday, monday + dt.timedelta(days=7)


def _label(day):
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def previous_week(week):
    monday, _ = week_bounds(week)
    return _label(monday - dt.timedelta(days=7))


def last_completed_week(today=None):
    today = today or dt.date.today()
    return _label(today - dt.timedelta(days=7))


def month_bounds(month):
    """'2026-11' -> (first day, first day of next month)."""
    m = re.match(r"^(\d{4})-(\d{2})$", month or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("month must look like 2026-11")
    year, mon = int(m.group(1)), int(m.group(2))
    start = dt.date(year, mon, 1)
    end = dt.date(year + (mon == 12), 1 if mon == 12 else mon + 1, 1)
    return start, end
