"""Remaining cash flows, accrued interest and period fraction w for a (bond, settlement) pair.

Convention (street / ICMA-style compounding at the coupon frequency f):
    dirty(y) = sum_k CF_k * (1 + y/f) ** -(w + k),      k = 0..n-1
    w        = (1 - alpha) * stub_fraction     alpha = fraction of current period elapsed
All figures are per 100 face and exact Decimal (50 digits), computed in a local context so the
result never depends on the caller's global decimal settings.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache

from .daycount import year_fraction
from .decimal_ctx import exact_ctx
from .instruments import Bond
from .schedule import Period, build_schedule


@dataclass(frozen=True)
class Flows:
    f: int
    w: Decimal
    amounts: tuple          # cash per 100 face, last one includes redemption
    pay_dates: tuple        # business-day adjusted
    accrued: Decimal
    c_first: Decimal        # coupon-only amount of the first remaining flow
    c_reg: Decimal          # regular coupon per period
    redemption: Decimal


@lru_cache(maxsize=8192)
def _schedule(bond: Bond) -> tuple:
    return build_schedule(bond.issue_date, bond.maturity_date, bond.frequency,
                          bond.bdc, bond.calendar, bond.eom)


def _dcf(bond: Bond, p: Period, a: date, b: date) -> Decimal:
    return year_fraction(bond.day_count, a, b, p.ref_start, p.ref_end, bond.frequency)


@lru_cache(maxsize=262144)
def remaining_flows(bond: Bond, settle: date) -> Flows:
    periods = _schedule(bond)
    if settle < periods[0].accrual_start:
        raise ValueError(f"{bond.isin}: settlement {settle} before issue {periods[0].accrual_start}")
    if settle >= periods[-1].accrual_end:
        raise ValueError(f"{bond.isin}: bond matured on or before settlement {settle}")
    idx = next(i for i, p in enumerate(periods) if p.accrual_end > settle)
    with exact_ctx():
        f = bond.frequency
        hundred_c = Decimal(100) * bond.coupon_rate
        c_reg = hundred_c / f
        amounts, dates = [], []
        for j in range(idx, len(periods)):
            p = periods[j]
            cpn = c_reg if p.is_regular else hundred_c * _dcf(bond, p, p.accrual_start, p.accrual_end)
            if j == len(periods) - 1:
                cpn_total = cpn + bond.redemption
            else:
                cpn_total = cpn
            amounts.append(cpn_total)
            dates.append(p.payment_date)
        p0 = periods[idx]
        full = _dcf(bond, p0, p0.accrual_start, p0.accrual_end)
        elapsed = _dcf(bond, p0, p0.accrual_start, settle)
        alpha = elapsed / full
        c_first = c_reg if p0.is_regular else hundred_c * full
        stub_fraction = Decimal(1) if p0.is_regular else Decimal(f) * full
        w = (Decimal(1) - alpha) * stub_fraction
        accrued = c_first * alpha
    return Flows(f=f, w=w, amounts=tuple(amounts), pay_dates=tuple(dates), accrued=accrued,
                 c_first=c_first, c_reg=c_reg, redemption=bond.redemption)
