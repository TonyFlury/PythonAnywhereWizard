"""Format one run timestamp for local and UTC script globals."""

import re
from datetime import datetime, timezone
from typing import NamedTuple

from PySide6.QtCore import QDate, QLocale, QTime


class Formats(NamedTuple):
    """Store the three text formats of one date or time component."""

    iso: str
    locale: str
    abbrev: str


class Clock(NamedTuple):
    """Keep read-only date, time and combined values for one time zone."""

    date: Formats
    time: Formats
    datetime: Formats


def ordinal(day):
    """Return the English ordinal for a day of the month."""

    # The numbers 11 to 13 use the same suffix regardless of their last digit.
    if 11 <= day <= 13:
        return f"{day}th"
    return str(day) + {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def clock(value, locale):
    """Return all formats of an aware datetime in the specified Qt locale."""
    date = QDate(value.year, value.month, value.day)
    time = QTime(value.hour, value.minute, value.second)
    pattern = locale.dateFormat(QLocale.LongFormat)

    # Use English ordinal days for the British date convention.
    if locale.name() == "en_GB":
        pattern = "dddd, '" + ordinal(value.day) + "' MMMM yyyy"
    # Some long date patterns omit the weekday or use a numeric month.
    if "ddd" not in pattern:
        pattern = "dddd, " + pattern
    pattern = re.sub(r"d{3,4}", "dddd", pattern)
    pattern = re.sub(r"M{1,4}月?", "MMMM", pattern)
    short = pattern.replace("dddd", "ddd").replace("MMMM", "MMM")
    dates = Formats(value.date().isoformat(), locale.toString(date, pattern), locale.toString(date, short))
    pattern = re.sub(r"\(t+\)|\[t+\]|t+", "", locale.timeFormat(QLocale.LongFormat)).strip().rstrip(",")
    fraction = locale.decimalPoint() + f"{value.microsecond:06d}"
    full = re.sub(r"(s{1,2})", r"\1'" + fraction + "'", pattern, count=1)
    times = Formats(value.timetz().isoformat(), locale.toString(time, full), locale.toString(time, pattern))
    combined = Formats(value.isoformat(), dates.locale + " " + times.locale, dates.abbrev + " " + times.abbrev)
    return Clock(dates, times, combined)


def clocks(instant=None, locale=None):
    """Return local and UTC clocks for one instant. Accept an aware test timestamp."""
    local = instant or datetime.now(timezone.utc).astimezone()
    language = locale or QLocale()
    return {"today": clock(local, language), "utc": clock(local.astimezone(timezone.utc), language)}
