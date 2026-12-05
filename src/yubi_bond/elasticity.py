"""Price elasticity.

Two distinct notions are provided because 'price elasticity' is used for both in practice:

1. Demand elasticity  (quantity demanded vs price): constant-elasticity model ln Q = a + e ln P,
   fitted by OLS with a seeded bootstrap confidence interval.
2. Price-yield elasticity (bond price vs yield): -ModifiedDuration * yield.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .engine import yield_to_clean
from .instruments import Bond


@dataclass(frozen=True)
class ElasticityFit:
    elasticity: float
    intercept: float
    r_squared: float
    std_error: float
    ci_low: float
    ci_high: float
    n: int
    regime: str

    def predict_quantity(self, price: float) -> float:
        return math.exp(self.intercept) * price ** self.elasticity

    @property
    def revenue_hint(self) -> str:
        if self.regime == "elastic":
            return "demand is elastic: a lower price increases total proceeds (P x Q)"
        if self.regime == "inelastic":
            return "demand is inelastic: a higher price increases total proceeds (P x Q)"
        return "elasticity is statistically indistinguishable from -1: proceeds are flat in price"


def _ols(xs: Sequence[float], ys: Sequence[float]):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0.0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    b = sxy / sxx
    return b, my - b * mx, sxx


def fit_constant_elasticity(prices: Sequence[float], quantities: Sequence[float],
                            bootstrap: int = 2000, seed: int = 20261205) -> ElasticityFit:
    if len(prices) != len(quantities) or len(prices) < 3:
        raise ValueError("need >= 3 matched (price, quantity) observations")
    if any((not math.isfinite(v)) or v <= 0 for v in list(prices) + list(quantities)):
        raise ValueError("prices and quantities must be finite and strictly positive")
    xs = [math.log(p) for p in prices]
    ys = [math.log(q) for q in quantities]
    res = _ols(xs, ys)
    if res is None:
        raise ValueError("no price variation: elasticity is not identified")
    b, a, sxx = res
    n = len(xs)
    sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    my = sum(ys) / n
    sst = sum((y - my) ** 2 for y in ys)
    r2 = 1.0 - sse / sst if sst > 0 else 1.0
    se = math.sqrt(sse / (n - 2) / sxx)
    rng = random.Random(seed)                       # deterministic bootstrap
    slopes = []
    for _ in range(bootstrap):
        idx = [rng.randrange(n) for _ in range(n)]
        r = _ols([xs[i] for i in idx], [ys[i] for i in idx])
        if r is not None:
            slopes.append(r[0])
    slopes.sort()
    if slopes:
        lo = slopes[int(0.025 * (len(slopes) - 1))]
        hi = slopes[int(math.ceil(0.975 * (len(slopes) - 1)))]
    else:
        lo = hi = b
    regime = "elastic" if hi < -1.0 else "inelastic" if lo > -1.0 else "unit/indeterminate"
    return ElasticityFit(b, a, r2, se, lo, hi, n, regime)


def arc_elasticity(p1: float, q1: float, p2: float, q2: float) -> float:
    """Midpoint (arc) elasticity between two observations."""
    if min(p1, q1, p2, q2) <= 0 or p1 == p2 or (q1 + q2) == 0:
        raise ValueError("invalid arc-elasticity inputs")
    return ((q2 - q1) / ((q1 + q2) / 2.0)) / ((p2 - p1) / ((p1 + p2) / 2.0))


def price_yield_elasticity(modified_duration: float, ytm: float) -> float:
    """% change in price per 1% change in yield (about -D_mod * y)."""
    return -modified_duration * ytm


def demand_elasticity_from_yield_quotes(bond: Bond, settle: date, yields: Sequence[float],
                                        quantities: Sequence[float], **kw) -> ElasticityFit:
    """Order flow arrives as (yield, size). Convert to clean prices with the engine, then fit."""
    prices = [yield_to_clean(bond, settle, y) for y in yields]
    return fit_constant_elasticity(prices, quantities, **kw)
