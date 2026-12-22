"""Is the library open right now, for the line on the home page.

The hours are also written out in home.html (Hours & Contact) and in
chat_faq.py: change all three together.
"""
from datetime import date, datetime, time, timedelta

OPENS, CLOSES = time(9, 0), time(18, 0)

# Public holidays of Kazakhstan as (month, day). One that falls on a weekend
# gives the next working day off; Christmas (7 January) doesn't move.
_MOVABLE = ((1, 1), (1, 2), (3, 8), (3, 15), (3, 21), (3, 22), (3, 23), (5, 1), (5, 7), (5, 9), (7, 6), (10, 25), (12, 16))
_FIXED = ((1, 7),)

# Add single days here: Kurban Ait when it is a weekday, days off moved by the
# government, the library's own closures. For example date(2027, 7, 5).
EXTRA_CLOSED: set[date] = set()


def _holidays(year: int) -> set[date]:
    days = {date(year, m, d) for m, d in _MOVABLE + _FIXED}
    for m, d in _MOVABLE:
        day = date(year, m, d)
        if day.weekday() >= 5:
            while day.weekday() >= 5 or day in days:
                day += timedelta(days=1)
            days.add(day)
    return days


def is_working_day(day: date) -> bool:
    return day.weekday() < 5 and day not in EXTRA_CLOSED and day not in _holidays(day.year)


def opening_status(now: datetime | None = None) -> dict:
    """{"open", "text", "changes_in"}: changes_in is the seconds until the text is out of date."""
    now = now or datetime.now()
    today, midnight = now.date(), datetime.combine(now.date() + timedelta(days=1), time())
    if is_working_day(today) and now.time() < CLOSES:
        if now.time() >= OPENS:
            is_open, text, until = True, f"Open until {CLOSES:%H:%M}", datetime.combine(today, CLOSES)
        else:
            is_open, text, until = False, f"Closed, opens today at {OPENS:%H:%M}", datetime.combine(today, OPENS)
    else:
        day = today + timedelta(days=1)
        while not is_working_day(day):
            day += timedelta(days=1)
        away = (day - today).days
        when = "tomorrow" if away == 1 else f"on {day:%A}" if away < 7 else f"on {day.day} {day:%B}"
        is_open, text, until = False, f"Closed, opens {when} at {OPENS:%H:%M}", midnight
    return {"open": is_open, "text": text, "changes_in": int((until - now).total_seconds()) + 1}
