"""Two independent pricing implementations that must agree (and are tested to agree):

* reference  - Decimal (50 digits), explicit term-by-term sum. The source of truth.
* fast       - float64, O(1) closed form (geometric series) for the price; O(n) loops only
               for risk and yield solving.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Tuple

from .decimal_ctx import exact_ctx
from .flows import Flows

# ----------------------------------------------------------------------------- reference

def ref_dirty_price(fl: Flows, y: Decimal) -> Decimal:
    with exact_ctx():
        g = Decimal(1) + y / fl.f
        if g <= 0:
            raise ValueError("yield <= -frequency: discount base is not positive")
        lng = g.ln()
        total = Decimal(0)
        for k, cf in enumerate(fl.amounts):
            total += cf * (-(fl.w + k) * lng).exp()
        return total


def ref_clean_price(fl: Flows, y: Decimal) -> Decimal:
    return ref_dirty_price(fl, y) - fl.accrued


def ref_risk(fl: Flows, y: Decimal) -> dict:
    """Macaulay, modified duration, convexity (all in years / years^2) and DV01 per 100 face."""
    with exact_ctx():
        g = Decimal(1) + y / fl.f
        lng = g.ln()
        p = d1 = mac_num = d2 = Decimal(0)
        for k, cf in enumerate(fl.amounts):
            e = fl.w + k
            pv = cf * (-e * lng).exp()
            p += pv
            mac_num += (e / fl.f) * pv
            d1 += e * pv / g / fl.f           # -dP/dy
            d2 += e * (e + 1) * pv / (g * g) / (fl.f * fl.f)   # d2P/dy2
        return {
            "dirty": p,
            "macaulay": mac_num / p,
            "modified": d1 / p,
            "convexity": d2 / p,
            "dv01": d1 * Decimal("0.0001"),
        }


def ref_yield_from_dirty(fl: Flows, dirty: Decimal, guess: float) -> Decimal:
    """Decimal Newton polish, seeded by the float solver. Converges quadratically."""
    with exact_ctx():
        y = Decimal(repr(guess))
        for _ in range(40):
            r = ref_risk(fl, y)
            err = r["dirty"] - dirty
            step = err / (-r["dv01"] / Decimal("0.0001"))      # P' = -D1
            y_new = y - step
            if abs(y_new - y) < Decimal("1e-35"):
                return y_new
            y = y_new
        return y

# ----------------------------------------------------------------------------- fast (float64)

@dataclass(frozen=True)
class FastBond:
    f: int
    w: float
    n: int
    c_first: float
    c_reg: float
    red: float
    accrued: float
    exps: Tuple[float, ...]
    cfs: Tuple[float, ...]


def compile_fast(fl: Flows) -> FastBond:
    return FastBond(
        f=fl.f, w=float(fl.w), n=len(fl.amounts), c_first=float(fl.c_first),
        c_reg=float(fl.c_reg), red=float(fl.redemption), accrued=float(fl.accrued),
        exps=tuple(float(fl.w) + k for k in range(len(fl.amounts))),
        cfs=tuple(float(a) for a in fl.amounts),
    )


def fast_dirty(fb: FastBond, y: float) -> float:
    """O(1) closed form: v^w * [c_first + c_reg * sum_{k=1}^{n-1} v^k + R * v^(n-1)]."""
    if not math.isfinite(y):
        raise ValueError("yield must be finite")
    g = 1.0 + y / fb.f
    if not g > 0.0:
        raise ValueError("yield <= -frequency")
    L = -math.log(g)                       # ln v
    vw = math.exp(fb.w * L)
    n = fb.n
    if n == 1:
        return vw * (fb.c_first + fb.red)
    m = n - 1
    if L == 0.0:
        s = float(m)
    else:
        s = math.exp(L) * math.expm1(m * L) / math.expm1(L)
    return vw * (fb.c_first + fb.c_reg * s + fb.red * math.exp(m * L))


def fast_clean(fb: FastBond, y: float) -> float:
    return fast_dirty(fb, y) - fb.accrued


def fast_dirty_loop(fb: FastBond, y: float) -> float:
    g = 1.0 + y / fb.f
    if not g > 0.0:
        raise ValueError("yield <= -frequency")
    return sum(cf * g ** (-e) for e, cf in zip(fb.exps, fb.cfs))


def fast_risk(fb: FastBond, y: float) -> dict:
    if not math.isfinite(y) or not (1.0 + y / fb.f) > 0.0:
        raise ValueError("yield must be finite and > -frequency")
    g = 1.0 + y / fb.f
    p = d1 = mac = d2 = 0.0
    f = fb.f
    for e, cf in zip(fb.exps, fb.cfs):
        pv = cf * g ** (-e)
        p += pv
        mac += (e / f) * pv
        d1 += e * pv / g / f
        d2 += e * (e + 1.0) * pv / (g * g) / (f * f)
    if not p > 0.0:
        raise ValueError("price underflows to zero at this yield")
    return {"dirty": p, "macaulay": mac / p, "modified": d1 / p, "convexity": d2 / p,
            "dv01": d1 * 1e-4}


def fast_yield_from_dirty(fb: FastBond, target: float, tol: float = 1e-14) -> float:
    """Safeguarded Newton (bracketing + bisection fallback). P(y) is strictly decreasing and
    convex on y > -f, so a unique root exists whenever 0 < target < P(-f+)."""
    if not (target > 0.0) or not math.isfinite(target):
        raise ValueError("target dirty price must be finite and > 0")
    f = fb.f

    def _p(y: float) -> float:
        try:
            return fast_dirty_loop(fb, y)
        except OverflowError:      # g**-e overflows near y = -f for long bonds: price is "infinite"
            return math.inf

    # Lower bracket: walk from -f/2 toward -f until P(lo) >= target (P -> +inf as y -> -f).
    lo = -0.5 * f
    for _ in range(60):
        if _p(lo) >= target:
            break
        lo = -f + 0.5 * (lo + f)
    else:
        raise ValueError("price above the maximum attainable (yield would be <= -frequency)")
    hi = 1.0
    while _p(hi) > target:
        hi *= 2.0
        if hi > 1e7:
            raise ValueError("price too low: no yield below 1e7 reproduces it")
    y = min(max(fb.c_reg * f / 100.0, 0.01), hi)
    for _ in range(200):
        g = 1.0 + y / f
        p = d1 = 0.0
        for e, cf in zip(fb.exps, fb.cfs):
            pv = cf * g ** (-e)
            p += pv
            d1 += e * pv
        dp = -d1 / (g * f)                      # dP/dy < 0
        err = p - target
        if err > 0.0:
            lo = y
        else:
            hi = y
        if abs(err) <= tol * target:
            return y
        y_new = y - err / dp if dp != 0.0 else float("nan")
        if not (lo < y_new < hi):
            y_new = 0.5 * (lo + hi)
        if abs(y_new - y) <= 1e-15 * (1.0 + abs(y)):
            return y_new
        y = y_new
    return y
