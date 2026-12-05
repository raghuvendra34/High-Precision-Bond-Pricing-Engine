import math
import unittest
from datetime import date
from decimal import Decimal

import _setup  # noqa: F401
from yubi_bond import (ZeroCurve, arc_elasticity, demand_elasticity_from_yield_quotes,
                       fit_constant_elasticity, price_on_curve, price_yield_elasticity,
                       price_from_yield, z_spread_from_clean)
from yubi_bond.loaders import load_bonds, load_orders
from yubi_bond.flows import remaining_flows
from helpers import make_bond
import os

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
S = date(2026, 12, 7)


class CurveTests(unittest.TestCase):
    def curve(self):
        return ZeroCurve(S, (0.5, 1, 2, 5, 10), (0.05, 0.055, 0.06, 0.065, 0.07))

    def test_nodes_reproduced_and_log_linear_between(self):
        c = self.curve()
        for t, z in zip(c.tenors, c.zero_rates):
            self.assertAlmostEqual(c.df(t), math.exp(-z * t), places=14)
        mid = c.log_df(1.5)
        self.assertAlmostEqual(mid, 0.5 * (0.055 * 1 + 0.06 * 2), places=14)

    def test_flat_extrapolation_and_zero_time(self):
        c = self.curve()
        self.assertEqual(c.df(0), 1.0)
        self.assertAlmostEqual(c.df(0.25), math.exp(-0.05 * 0.25), places=14)
        self.assertAlmostEqual(c.df(30), math.exp(-0.07 * 30), places=14)

    def test_discount_factors_monotone_for_positive_rates(self):
        c = self.curve()
        dfs = [c.df(0.1 * i) for i in range(1, 400)]
        self.assertTrue(all(a > b for a, b in zip(dfs, dfs[1:])))

    def test_rejects_bad_curves(self):
        for args in (((1, 1), (0.05, 0.05)), ((2, 1), (0.05, 0.05)), ((0, 1), (0.05, 0.05)),
                     ((), ()), ((1,), (float("nan"),)), ((1, 2), (0.05,))):
            with self.assertRaises(ValueError):
                ZeroCurve(S, *args)

    def test_price_equals_independent_sum_and_zero_spread_round_trip(self):
        b = make_bond("0.07", 2, date(2024, 6, 15), date(2031, 6, 15))
        c = self.curve()
        fl = remaining_flows(b, S)
        expect = sum(float(a) * math.exp(-c.log_df(((d - S).days) / 365.0))
                     for a, d in zip(fl.amounts, fl.pay_dates))
        self.assertAlmostEqual(price_on_curve(b, S, c)["dirty"], expect, places=12)
        mkt = 96.5
        z = z_spread_from_clean(b, S, c, mkt)
        self.assertAlmostEqual(price_on_curve(b, S, c, z)["clean"], mkt, places=10)

    def test_spread_monotone(self):
        b = make_bond("0.07", 2, date(2024, 6, 15), date(2031, 6, 15))
        c = self.curve()
        ps = [price_on_curve(b, S, c, z)["clean"] for z in (-0.01, 0.0, 0.01, 0.05)]
        self.assertTrue(all(a > b_ for a, b_ in zip(ps, ps[1:])))

    def test_valuation_date_must_match_settlement(self):
        with self.assertRaises(ValueError):
            price_on_curve(make_bond(), date(2026, 12, 8), self.curve())

    def test_unreachable_price_rejected(self):
        with self.assertRaises(ValueError):
            z_spread_from_clean(make_bond("0.07", 2, date(2024, 6, 15), date(2031, 6, 15)), S, self.curve(), 1e-3)


class ElasticityTests(unittest.TestCase):
    def test_exact_recovery_without_noise(self):
        ps = [90, 92.5, 95, 97, 100, 103]
        qs = [1e6 * p ** -2.0 for p in ps]
        f = fit_constant_elasticity(ps, qs, bootstrap=200)
        self.assertAlmostEqual(f.elasticity, -2.0, places=10)
        self.assertAlmostEqual(f.r_squared, 1.0, places=10)
        self.assertAlmostEqual(f.predict_quantity(98), 1e6 * 98 ** -2.0, delta=1e-4)
        self.assertEqual(f.regime, "elastic")

    def test_inelastic_regime(self):
        ps = [90, 92.5, 95, 97, 100, 103]
        f = fit_constant_elasticity(ps, [1e6 * p ** -0.4 for p in ps], bootstrap=200)
        self.assertEqual(f.regime, "inelastic")
        self.assertIn("higher price", f.revenue_hint)

    def test_deterministic_bootstrap(self):
        ps = [90, 92.5, 95, 97, 100, 103, 99, 94]
        qs = [1e6 * p ** -1.5 * (1 + 0.02 * (i % 3 - 1)) for i, p in enumerate(ps)]
        self.assertEqual(fit_constant_elasticity(ps, qs), fit_constant_elasticity(ps, qs))

    def test_rejects_bad_data(self):
        for ps, qs in (([1, 2], [1, 2]), ([1, 2, 3], [1, 2]), ([1, -2, 3], [1, 2, 3]),
                       ([1, 2, 3], [1, 0, 3]), ([5, 5, 5], [1, 2, 3]), ([1, 2, float("nan")], [1, 2, 3])):
            with self.assertRaises(ValueError):
                fit_constant_elasticity(ps, qs)

    def test_arc_elasticity(self):
        self.assertAlmostEqual(arc_elasticity(10, 100, 12, 80), (-20 / 90) / (2 / 11), places=12)
        with self.assertRaises(ValueError):
            arc_elasticity(10, 100, 10, 80)

    def test_price_yield_elasticity_matches_finite_difference(self):
        b = make_bond("0.08", 2, date(2020, 1, 15), date(2030, 1, 15))
        s, y, h = date(2026, 1, 15), 0.08, 1e-6
        q = price_from_yield(b, s, y)
        pu = price_from_yield(b, s, y + h, False).dirty
        pd = price_from_yield(b, s, y - h, False).dirty
        fd = ((pu - pd) / (2 * h)) * (y / q.dirty)
        self.assertAlmostEqual(price_yield_elasticity(q.modified, y), fd, places=6)
        self.assertLess(q.yield_elasticity, 0)

    def test_sample_order_flow_recovers_known_elasticity(self):
        settle, bonds, _ = load_bonds(os.path.join(DATA, "sample_bonds.json"))
        orders = load_orders(os.path.join(DATA, "sample_orders.json"))
        bond = next(b for b in bonds if b.isin == orders["isin"])
        f = demand_elasticity_from_yield_quotes(bond, settle, orders["yields"], orders["quantities"])
        self.assertLess(abs(f.elasticity - orders["true_elasticity_for_validation"]), 0.15)
        self.assertLessEqual(f.ci_low, orders["true_elasticity_for_validation"])
        self.assertGreaterEqual(f.ci_high, orders["true_elasticity_for_validation"])


if __name__ == "__main__":
    unittest.main()
