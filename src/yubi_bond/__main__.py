"""End-to-end demo:  python -m yubi_bond [--bonds F] [--curve F] [--orders F] [--no-bench]"""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

from . import bench
from .curve import price_on_curve, z_spread_from_clean
from .elasticity import fit_constant_elasticity, price_yield_elasticity
from .engine import clean_to_yield, price_from_yield, reference_quote, yield_to_clean
from .loaders import load_bonds, load_curve, load_orders
from . import pricing as pr
from .flows import remaining_flows
from .engine import compile_bond
from .elasticity import demand_elasticity_from_yield_quotes

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="yubi_bond")
    ap.add_argument("--bonds", default=str(ROOT / "data" / "sample_bonds.json"))
    ap.add_argument("--curve", default=str(ROOT / "data" / "sample_curve.json"))
    ap.add_argument("--orders", default=str(ROOT / "data" / "sample_orders.json"))
    ap.add_argument("--no-bench", action="store_true")
    a = ap.parse_args(argv)

    settle, bonds, yields = load_bonds(a.bonds)
    curve = load_curve(a.curve)
    print(f"== 1. Pricing at settlement {settle} (per 100 face) ==")
    hdr = f"{'ISIN':22}{'YTM%':>7}{'Clean':>12}{'Accrued':>10}{'Dirty':>12}{'ModDur':>8}{'DV01':>8}{'Conv':>9}{'P-y elast':>10}"
    print(hdr)
    worst = 0.0
    for b, y in zip(bonds, yields):
        q = price_from_yield(b, settle, y)
        ref = reference_quote(b, settle, Decimal(repr(y)))
        worst = max(worst, abs(q.clean - float(ref["clean"])))
        print(f"{b.isin:22}{y*100:7.3f}{q.clean:12.6f}{q.accrued:10.6f}{q.dirty:12.6f}"
              f"{q.modified:8.4f}{q.dv01:8.5f}{q.convexity:9.3f}{q.yield_elasticity:10.4f}")
    print(f"max |fast - Decimal reference| clean price = {worst:.2e}")

    print("\n== 2. Yield round-trip (price -> yield) ==")
    for b, y in zip(bonds, yields):
        p = yield_to_clean(b, settle, y)
        y2 = clean_to_yield(b, settle, p)
        print(f"{b.isin:22} y_in={y:.8f}  y_out={y2:.8f}  |err|={abs(y-y2):.1e}")

    print("\n== 3. Curve pricing and z-spread (market clean price vs zero curve) ==")
    for b, y in zip(bonds, yields):
        mkt = yield_to_clean(b, settle, y)
        base = price_on_curve(b, settle, curve)
        z = z_spread_from_clean(b, settle, curve, mkt)
        chk = price_on_curve(b, settle, curve, z)["clean"]
        print(f"{b.isin:22} curve clean={base['clean']:10.4f}  market clean={mkt:10.4f}  z-spread={z*1e4:8.2f} bp  reprice err={abs(chk-mkt):.1e}")

    print("\n== 4. Price elasticity of demand (order flow: yield, size) ==")
    orders = load_orders(a.orders)
    bond = next(b for b in bonds if b.isin == orders["isin"])
    fit = demand_elasticity_from_yield_quotes(bond, settle, orders["yields"], orders["quantities"])
    print(f"{orders['isin']}: elasticity = {fit.elasticity:.3f}  (95% bootstrap CI [{fit.ci_low:.3f}, {fit.ci_high:.3f}], "
          f"R2={fit.r_squared:.3f}, n={fit.n}) -> {fit.regime}")
    print(f"  {fit.revenue_hint}")
    if "true_elasticity_for_validation" in orders:
        print(f"  (synthetic data generated with true elasticity {orders['true_elasticity_for_validation']})")

    if not a.no_bench:
        print("\n== 5. Benchmark (single thread, seeded; see SUBMISSION.md for environment) ==")
        r = bench.run(settle)
        for k, v in r.items():
            print(f"  {k:34} {v:,.4g}" if isinstance(v, float) else f"  {k:34} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
