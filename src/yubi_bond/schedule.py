"""Coupon schedule generation (backward from maturity, short-first-stub aware)."""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from .calendars import BusinessDayConvention, Calendar


@dataclass(frozen=True)
class Period:
    accrual_start: date   # issue date for a short first stub, else the notional start
    accrual_end: date     # unadjusted coupon date (accrual and yield maths use unadjusted dates)
    ref_start: date       # notional regular period (needed by ACT/ACT ICMA)
    ref_end: date
    payment_date: date    # business-day adjusted accrual_end (used for cash-flow timing on curves)

    @property
    def is_regular(self) -> bool:
        return self.accrual_start == self.ref_start and self.accrual_end == self.ref_end


def _shift(anchor: date, months: int, eom: bool) -> date:
    total = anchor.year * 12 + (anchor.month - 1) + months
    y, m0 = divmod(total, 12)
    last = calendar.monthrange(y, m0 + 1)[1]
    day = last if eom else min(anchor.day, last)
    return date(y, m0 + 1, day)


def build_schedule(
    issue: date,
    maturity: date,
    frequency: int,
    bdc: BusinessDayConvention,
    cal: Calendar,
    eom: bool = False,
) -> tuple:
    if frequency not in (1, 2, 4, 12):
        raise ValueError("frequency must be 1, 2, 4 or 12")
    if maturity <= issue:
        raise ValueError("maturity must be after issue")
    if eom and maturity.day != calendar.monthrange(maturity.year, maturity.month)[1]:
        raise ValueError("eom=True requires a month-end maturity")
    step = 12 // frequency
    dates = [maturity]
    k = 1
    while True:
        d = _shift(maturity, -k * step, eom)  # always derived from maturity: no day-drift
        dates.append(d)
        if d <= issue:
            break
        k += 1
    dates.reverse()
    periods = []
    for i in range(len(dates) - 1):
        rs, re_ = dates[i], dates[i + 1]
        periods.append(
            Period(
                accrual_start=max(rs, issue),
                accrual_end=re_,
                ref_start=rs,
                ref_end=re_,
                payment_date=cal.adjust(re_, bdc),
            )
        )
    return tuple(periods)
