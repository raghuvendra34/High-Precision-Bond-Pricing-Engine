"""Public pricing API: single quotes, round-trips, and deterministic batches."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from functools import lru_cache
from typing import Iterable, List, Optional

from .flows import Flows, remaining_flows
from .instruments import Bond
from . import pricing as pr


@lru_cache(maxsize=262144)
def compile_bond(bond: Bond, settle: date) -> pr.FastBond:
    return pr.compile_fast(remaining_flows(bond, settle))


@dataclass(frozen=True)
class Quote:
    isin: str
    settlement: date
    ytm: float
    clean: float
    dirty: float
    accrued: float
    macaulay: Optional[float] = None
    modified: Optional[float] = None
    convexity: Optional[float] = None
    dv01: Optional[float] = None
    yield_elasticity: Optional[float] = None


def round_price(x: float | Decimal, dp: int = 6) -> Decimal:
    return Decimal(repr(x) if isinstance(x, float) else x).quantize(Decimal(1).scaleb(-dp), ROUND_HALF_EVEN)


def yield_to_clean(bond: Bond, settle: date, ytm: float) -> float:
    return pr.fast_clean(compile_bond(bond, settle), ytm)


def clean_to_yield(bond: Bond, settle: date, clean: float) -> float:
    fb = compile_bond(bond, settle)
    return pr.fast_yield_from_dirty(fb, clean + fb.accrued)


def price_from_yield(bond: Bond, settle: date, ytm: float, with_risk: bool = True) -> Quote:
    fb = compile_bond(bond, settle)
    dirty = pr.fast_dirty(fb, ytm)
    if not with_risk:
        return Quote(bond.isin, settle, ytm, dirty - fb.accrued, dirty, fb.accrued)
    r = pr.fast_risk(fb, ytm)
    return Quote(bond.isin, settle, ytm, dirty - fb.accrued, dirty, fb.accrued,
                 r["macaulay"], r["modified"], r["convexity"], r["dv01"],
                 -r["modified"] * ytm)


def price_batch(bonds: Iterable[Bond], settle: date, yields: Iterable[float],
                with_risk: bool = False) -> List[Quote]:
    """Order-preserving, side-effect-free (the caches only memoise pure functions)."""
    return [price_from_yield(b, settle, y, with_risk) for b, y in zip(bonds, yields)]


def reference_quote(bond: Bond, settle: date, ytm: Decimal) -> dict:
    fl: Flows = remaining_flows(bond, settle)
    d = pr.ref_dirty_price(fl, ytm)
    return {"dirty": d, "clean": d - fl.accrued, "accrued": fl.accrued, **pr.ref_risk(fl, ytm)}
