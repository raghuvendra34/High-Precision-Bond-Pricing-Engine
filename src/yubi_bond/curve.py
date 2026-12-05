"""Market data: zero curve (continuous compounding, log-linear discount factors) and curve pricing."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .flows import remaining_flows
from .instruments import Bond


@dataclass(frozen=True)
class ZeroCurve:
    valuation_date: date
    tenors: tuple       # years, strictly increasing, > 0
    zero_rates: tuple   # continuously compounded

    def __post_init__(self):
        if len(self.tenors) != len(self.zero_rates) or not self.tenors:
            raise ValueError("curve needs >= 1 node and equal-length tenors / rates")
        for t, z in zip(self.tenors, self.zero_rates):
            if not (math.isfinite(t) and math.isfinite(z)):
                raise ValueError("non-finite curve input")
            if t <= 0:
                raise ValueError("tenors must be > 0")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])):
            raise ValueError("tenors must be strictly increasing")

    def log_df(self, t: float) -> float:
        """-ln DF(t): linear in t between nodes (log-linear DF); flat zero rate outside the nodes."""
        ts, zs = self.tenors, self.zero_rates
        if t <= 0:
            return 0.0
        if t <= ts[0]:
            return zs[0] * t
        if t >= ts[-1]:
            return zs[-1] * t
        lo, hi = 0, len(ts) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if ts[mid] <= t:
                lo = mid
            else:
                hi = mid
        a, b = zs[lo] * ts[lo], zs[hi] * ts[hi]
        return a + (b - a) * (t - ts[lo]) / (ts[hi] - ts[lo])

    def df(self, t: float) -> float:
        return math.exp(-self.log_df(t))


def _dirty_on_curve(bond: Bond, settle: date, curve: ZeroCurve, z: float) -> float:
    fl = remaining_flows(bond, settle)
    total = 0.0
    for cf, pd in zip(fl.amounts, fl.pay_dates):
        t = (pd - curve.valuation_date).days / 365.0
        total += float(cf) * math.exp(-(curve.log_df(t) + z * max(t, 0.0)))
    return total


def price_on_curve(bond: Bond, settle: date, curve: ZeroCurve, z_spread: float = 0.0) -> dict:
    if settle != curve.valuation_date:
        raise ValueError("curve valuation date must equal settlement date")
    fl = remaining_flows(bond, settle)
    dirty = _dirty_on_curve(bond, settle, curve, z_spread)
    return {"dirty": dirty, "accrued": float(fl.accrued), "clean": dirty - float(fl.accrued)}


def z_spread_from_clean(bond: Bond, settle: date, curve: ZeroCurve, clean: float) -> float:
    """Constant continuous spread over the curve that reprices the bond (bisection, monotone)."""
    fl = remaining_flows(bond, settle)
    target = clean + float(fl.accrued)
    lo, hi = -0.5, 2.0
    if not (_dirty_on_curve(bond, settle, curve, hi) <= target <= _dirty_on_curve(bond, settle, curve, lo)):
        raise ValueError("price outside the z-spread search range [-50%, 200%]")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if _dirty_on_curve(bond, settle, curve, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-15:
            break
    return 0.5 * (lo + hi)
