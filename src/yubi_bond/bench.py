"""Reproducible micro-benchmarks (seeded; single process, single thread)."""
from __future__ import annotations

import random
import statistics
import time
from datetime import date, timedelta
from decimal import Decimal

from . import pricing as pr
from .calendars import BusinessDayConvention, Calendar
from .daycount import DayCount
from .engine import compile_bond
from .flows import remaining_flows
from .instruments import Bond


def random_bonds(n: int, settle: date, seed: int = 42):
    rng = random.Random(seed)
    dcs = list(DayCount)
    out = []
    while len(out) < n:
        f = rng.choice((1, 2, 4, 12))
        years = rng.randint(1, 30)
        issue = settle - timedelta(days=rng.randint(30, 2500))
        mat = date(settle.year + years, rng.randint(1, 12), rng.randint(1, 28))
        out.append(Bond(f"RND{len(out):06d}", Decimal(rng.randint(0, 1400)) / 10000, f, issue, mat,
                        rng.choice(dcs), rng.choice(list(BusinessDayConvention)),
                        Decimal(100), False, Calendar()))
    return out


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def run(settle: date, n_bonds: int = 2000, reps: int = 50) -> dict:
    remaining_flows.cache_clear(); compile_bond.cache_clear()
    bonds = random_bonds(n_bonds, settle)
    rng = random.Random(1)
    t0 = time.perf_counter()
    fbs = [compile_bond(b, settle) for b in bonds]
    t_compile = time.perf_counter() - t0

    ys = [rng.uniform(0.02, 0.14) for _ in range(len(fbs) * reps)]
    t0 = time.perf_counter()
    acc = 0.0
    for i, y in enumerate(ys):
        acc += pr.fast_dirty(fbs[i % len(fbs)], y)
    t_price = time.perf_counter() - t0

    lat = []
    for i in range(20000):
        fb = fbs[i % len(fbs)]; y = ys[i]
        a = time.perf_counter_ns(); pr.fast_dirty(fb, y); lat.append(time.perf_counter_ns() - a)
    timer_floor = []
    for _ in range(20000):
        a = time.perf_counter_ns(); timer_floor.append(time.perf_counter_ns() - a)

    t0 = time.perf_counter()
    for i in range(len(fbs)):
        pr.fast_risk(fbs[i], ys[i])
    t_risk = time.perf_counter() - t0

    sample = fbs[:500]
    targets = [pr.fast_dirty(fb, ys[i]) for i, fb in enumerate(sample)]
    t0 = time.perf_counter()
    solved = [pr.fast_yield_from_dirty(fb, t) for fb, t in zip(sample, targets)]
    t_solve = time.perf_counter() - t0
    max_solve_err = max(abs(s - ys[i]) for i, s in enumerate(solved))

    flows = [remaining_flows(b, settle) for b in bonds[:200]]
    t0 = time.perf_counter()
    for i, fl in enumerate(flows):
        pr.ref_dirty_price(fl, Decimal(repr(ys[i])))
    t_ref = (time.perf_counter() - t0) / len(flows)
    max_parity = max(abs(pr.fast_dirty(fbs[i], ys[i]) - float(pr.ref_dirty_price(flows[i], Decimal(repr(ys[i])))))
                     for i in range(len(flows)))
    return {
        "n_bonds": len(bonds),
        "compile_bonds_per_s": len(bonds) / t_compile,
        "price_calls_per_s": len(ys) / t_price,
        "price_latency_ns_p50": _pct(lat, .5) - _pct(timer_floor, .5),
        "price_latency_ns_p99": _pct(lat, .99) - _pct(timer_floor, .5),
        "price_latency_ns_max": max(lat),
        "risk_calls_per_s": len(fbs) / t_risk,
        "yield_solves_per_s": len(sample) / t_solve,
        "max_yield_roundtrip_error": max_solve_err,
        "reference_price_us_per_call": t_ref * 1e6,
        "fast_vs_reference_speedup": (t_ref * 1e6) / (1e6 * t_price / len(ys)),
        "max_abs_fast_vs_reference_diff": max_parity,
        "checksum": round(acc, 6),
    }
