"""Day-count conventions. All fractions are returned as Decimal (exact to 50 digits)."""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional

from .decimal_ctx import exact_ctx


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360US"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"


def _last_feb(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def days_30_360_us(a: date, b: date) -> int:
    """30/360 US (NASD / bond basis) with the end-of-February rules."""
    d1, d2 = a.day, b.day
    if _last_feb(a) and _last_feb(b):
        d2 = 30
    if _last_feb(a):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def days_30e_360(a: date, b: date) -> int:
    d1, d2 = min(a.day, 30), min(b.day, 30)
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def _days_in_year(y: int) -> int:
    return 366 if calendar.isleap(y) else 365


def year_fraction(
    dc: DayCount,
    a: date,
    b: date,
    ref_start: Optional[date] = None,
    ref_end: Optional[date] = None,
    frequency: Optional[int] = None,
) -> Decimal:
    """Year fraction from a to b (a <= b) under convention dc.

    ACT/ACT ICMA needs the reference (notional regular) coupon period and frequency.
    """
    if b < a:
        raise ValueError(f"end {b} before start {a}")
    if a == b:
        return Decimal(0)
    with exact_ctx():
        if dc is DayCount.ACT_360:
            return Decimal((b - a).days) / Decimal(360)
        if dc is DayCount.ACT_365F:
            return Decimal((b - a).days) / Decimal(365)
        if dc is DayCount.THIRTY_360_US:
            return Decimal(days_30_360_us(a, b)) / Decimal(360)
        if dc is DayCount.THIRTY_E_360:
            return Decimal(days_30e_360(a, b)) / Decimal(360)
        if dc is DayCount.ACT_ACT_ISDA:
            if a.year == b.year:
                return Decimal((b - a).days) / Decimal(_days_in_year(a.year))
            first = Decimal((date(a.year + 1, 1, 1) - a).days) / Decimal(_days_in_year(a.year))
            last = Decimal((b - date(b.year, 1, 1)).days) / Decimal(_days_in_year(b.year))
            return first + last + Decimal(b.year - a.year - 1)
        if dc is DayCount.ACT_ACT_ICMA:
            if ref_start is None or ref_end is None or not frequency:
                raise ValueError("ACT/ACT ICMA requires ref_start, ref_end and frequency")
            ref_days = (ref_end - ref_start).days
            if ref_days <= 0:
                raise ValueError("invalid ICMA reference period")
            return Decimal((b - a).days) / (Decimal(frequency) * Decimal(ref_days))
    raise ValueError(f"unsupported day count {dc}")
