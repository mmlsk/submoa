"""Scheduled US releases that move index ETFs. A calendar, nothing more.

Three releases are listed by date: the Federal Reserve's rate decision
(statement at 14:00 New York time on the second day of a meeting), the
Consumer Price Index and the Employment Situation (both at 08:30). The
monthly option expiry is the third Friday and is worked out.

Dates are copied from the publishers, which also list changes such as
the releases delayed by the 2025 lapse in appropriations:

    https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
    https://www.bls.gov/schedule/2024/home.htm  (and 2025, 2026)
    https://www.bls.gov/schedule/news_release/cpi.htm
    https://www.bls.gov/schedule/news_release/empsit.htm

Outside FIRST to LAST the calendar does not know, and says so. A year is
added by hand when the publishers list it.
"""
from datetime import date, timedelta

DEFINITION = "events_v1_2027-01-01"
FIRST, LAST = date(2024, 1, 1), date(2027, 12, 31)
AT = {"cpi": 8 * 60 + 30, "jobs": 8 * 60 + 30, "fomc": 14 * 60}   # minutes


def _days(year, text):
    """'1-31 3-20' -> {date(year, 1, 31), date(year, 3, 20)}"""
    return {date(year, *map(int, item.split("-"))) for item in text.split()}


FOMC = (
    _days(2024, "1-31 3-20 5-1 6-12 7-31 9-18 11-7 12-18")
    | _days(2025, "1-29 3-19 5-7 6-18 7-30 9-17 10-29 12-10")
    | _days(2026, "1-28 3-18 4-29 6-17 7-29 9-16 10-28 12-9")
    | _days(2027, "1-27 3-17 4-28 6-9 7-28 9-15 10-27 11-17"))
CPI = (
    _days(2024, "1-11 2-13 3-12 4-10 5-15 6-12 7-11 8-14 9-11 10-10 "
                "11-13 12-11")
    | _days(2025, "1-15 2-12 3-12 4-10 5-13 6-11 7-15 8-12 9-11 10-24 "
                  "12-18")
    | _days(2026, "1-13 2-13 3-11 4-10 5-12 6-10 7-14 8-12 9-11 10-14 "
                  "11-10 12-10")
    | _days(2027, "1-13 2-11 3-10 4-13 5-12 6-10 7-14 8-11 9-14 10-14 "
                  "11-10 12-10"))
JOBS = (
    _days(2024, "1-5 2-2 3-8 4-5 5-3 6-7 7-5 8-2 9-6 10-4 11-1 12-6")
    | _days(2025, "1-10 2-7 3-7 4-4 5-2 6-6 7-3 8-1 9-5 11-20 12-16")
    | _days(2026, "1-9 2-11 3-6 4-3 5-8 6-5 7-2 8-7 9-4 10-2 11-6 12-4")
    | _days(2027, "1-8 2-5 3-5 4-2 5-7 6-4 7-2 8-6 9-3 10-8 11-5 12-3"))
LISTED = {"fomc": FOMC, "cpi": CPI, "jobs": JOBS}


def third_friday(year, month):
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def on(day):
    """Names of that day's events in a fixed order, or None if the
    calendar does not reach that day."""
    if not FIRST <= day <= LAST:
        return None
    found = [name for name, days in LISTED.items() if day in days]
    if day == third_friday(day.year, day.month):
        found.append("opex")
    return found


def read(day, minute):
    """What an entry is told: the day's events and which are out by now.

    `minute` is minutes after midnight in New York at the end of the bar.
    """
    found = on(day)
    if found is None:
        return {"definition": DEFINITION, "events": None,
                "reason": f"the calendar ends on {LAST.isoformat()}"
                if day > LAST else
                f"the calendar starts on {FIRST.isoformat()}"}
    return {"definition": DEFINITION, "events": found,
            "out": [name for name in found
                    if name in AT and minute >= AT[name]]}
