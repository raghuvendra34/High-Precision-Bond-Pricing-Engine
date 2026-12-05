import math
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal, getcontext, localcontext
from fractions import Fraction

import _setup  # noqa: F401
from yubi_bond import (BusinessDayConvention as B, DayCount, clean_to_yield, price_batch,
                       price_from_yield, reference_quote, yield_to_clean)
from yubi_bond import pricing as pr
from yubi_bond.engine import compile_bond
from yubi_bond.flows import remaining_flows
from helpers import make_bond, random_bonds

SETTLE = date(2026, 12, 7)


def exact_price_regular(coupon: Fraction, f: int, n: int, y: Fraction, red=Fraction(100)) -> Fraction:
    """Third, fully independent implementation: exact rational arithmetic, integer exponents,
    valid when settlement is exactly on a coupon date (w = 1 for the first flow after it... w=1)."""
    g = 1 + y / f
    c = 100 * coupon / f
    return sum(c / g ** k for k in range(1, n + 1)) + red / g ** n


class PricingInvariants(unittest.TestCase):
    # ---------------------------------------------------------------- exactness
    def test_matches_exact_rational_arithmetic(self):
        b = make_bond("0.06", 2, date(2020, 1, 15), date(2030, 1, 15), DayCount.THIRTY_360_US)
        s = date(2026, 1, 15)                                  # on a coupon date: 8 periods left
        for y in ("0.05", "0.0612345", "0.0", "-0.01", "0.25"):
            exact = exact_price_regular(Fraction("0.06"), 2, 8, Fraction(y))
            ref = reference_quote(b, s, Decimal(y))["dirty"]
            self.assertLess(abs(Fraction(ref) - exact), Fraction(1, 10 ** 40), y)
            self.assertAlmostEqual(price_from_yield(b, s, float(y)).dirty, float(exact), places=10)

    def test_textbook_value(self):
        # 10y 6% semi-annual bond at 5% yield on a coupon date: 107.7946 (per 100)
        b = make_bond("0.06", 2, date(2020, 1, 15), date(2030, 1, 15))
        # 20 periods remain at issue date
        q = price_from_yield(b, date(2020, 1, 15), 0.05)
        self.assertEqual(round(q.clean, 4), 107.7946)

    # ---------------------------------------------------------------- par / accrual
    def test_par_bond_prices_at_100_on_every_coupon_date(self):
        for dc in (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360, DayCount.ACT_ACT_ICMA):
            for f in (1, 2, 4, 12):
                b = make_bond("0.0725", f, date(2020, 1, 15), date(2032, 1, 15), dc)
                for k in range(0, 12 * 5, 12 // f):
                    y, m = divmod(0 + (k + 0), 12)
                    s = date(2021 + (k // 12), 1 + (k % 12), 15)
                    if s >= b.maturity_date:
                        continue
                    if (s.month - 1) % (12 // f) != 0:
                        continue
                    q = price_from_yield(b, s, 0.0725)
                    self.assertAlmostEqual(q.clean, 100.0, places=9, msg=f"{dc} f={f} {s}")
                    self.assertAlmostEqual(q.accrued, 0.0, places=12)

    def test_accrued_is_proportional_and_bounded(self):
        b = make_bond("0.08", 2, date(2020, 1, 15), date(2030, 1, 15), DayCount.ACT_ACT_ICMA)
        prev = -1.0
        d = date(2026, 1, 15)
        while d < date(2026, 7, 15):
            fl = remaining_flows(b, d)
            expected = 4.0 * (d - date(2026, 1, 15)).days / 181.0
            self.assertAlmostEqual(float(fl.accrued), expected, places=12)
            self.assertGreaterEqual(float(fl.accrued), prev)
            self.assertLess(float(fl.accrued), 4.0)
            prev = float(fl.accrued)
            d += timedelta(days=7)

    def test_clean_plus_accrued_is_dirty(self):
        for b in random_bonds(100, 3):
            q = price_from_yield(b, SETTLE, 0.07, with_risk=False)
            self.assertAlmostEqual(q.clean + q.accrued, q.dirty, places=10)

    def test_no_arbitrage_across_coupon_date(self):
        b = make_bond("0.08", 2, date(2020, 1, 15), date(2030, 1, 15), DayCount.THIRTY_360_US)
        before = price_from_yield(b, date(2026, 7, 14), 0.08, False).dirty
        after = price_from_yield(b, date(2026, 7, 15), 0.08, False).dirty
        self.assertLess(abs(before - (after + 4.0)), 0.05)       # one day of carry, no jump

    # ---------------------------------------------------------------- shape
    def test_price_strictly_decreasing_and_convex_in_yield(self):
        for b in random_bonds(60, 5):
            fb = compile_bond(b, SETTLE)
            ys = [-0.02 + 0.005 * i for i in range(60)]
            ps = [pr.fast_dirty(fb, y) for y in ys]
            self.assertTrue(all(p1 > p2 for p1, p2 in zip(ps, ps[1:])), b)
            self.assertTrue(all(p0 - 2 * p1 + p2 > -1e-9 for p0, p1, p2 in zip(ps, ps[1:], ps[2:])), b)

    def test_zero_yield_is_sum_of_cash_flows(self):
        b = make_bond("0.06", 2)
        fl = remaining_flows(b, date(2026, 1, 15))
        self.assertAlmostEqual(price_from_yield(b, date(2026, 1, 15), 0.0, False).dirty,
                               float(sum(fl.amounts)), places=10)

    def test_negative_yield_ok_but_not_below_minus_f(self):
        b = make_bond("0.01", 2)
        self.assertGreater(price_from_yield(b, date(2026, 1, 15), -0.01, False).dirty, 100)
        for bad in (-2.0, -2.5):
            with self.assertRaises(ValueError):
                price_from_yield(b, date(2026, 1, 15), bad)

    # ---------------------------------------------------------------- round-trip & parity
    def test_yield_round_trip_random_bonds(self):
        rng = random.Random(1)
        for b in random_bonds(300, 8):
            y = rng.uniform(-0.01, 0.30)
            p = yield_to_clean(b, SETTLE, y)
            self.assertLess(abs(clean_to_yield(b, SETTLE, p) - y), 1e-10, (b, y))

    def test_round_trip_extremes(self):
        long_monthly = make_bond("0.09", 12, date(2020, 1, 31), date(2056, 1, 31), eom=True)
        for y in (-0.5, -0.05, 0.0, 0.5, 3.0):
            p = yield_to_clean(long_monthly, date(2026, 12, 7), y)
            self.assertLess(abs(clean_to_yield(long_monthly, date(2026, 12, 7), p) - y), 1e-9)

    def test_fast_equals_reference_random_bonds(self):
        rng = random.Random(2)
        for b in random_bonds(300, 9):
            y = rng.uniform(-0.01, 0.25)
            fast = price_from_yield(b, SETTLE, y)
            ref = reference_quote(b, SETTLE, Decimal(repr(y)))
            self.assertLess(abs(fast.dirty - float(ref["dirty"])), 1e-9, b)
            self.assertLess(abs(fast.accrued - float(ref["accrued"])), 1e-12)
            self.assertLess(abs(fast.modified - float(ref["modified"])), 1e-9)
            self.assertLess(abs(fast.convexity - float(ref["convexity"])), 1e-7)

    def test_closed_form_equals_loop(self):
        rng = random.Random(3)
        for b in random_bonds(200, 10):
            fb = compile_bond(b, SETTLE)
            y = rng.uniform(-0.01, 0.4)
            self.assertLess(abs(pr.fast_dirty(fb, y) - pr.fast_dirty_loop(fb, y)), 1e-8)

    def test_decimal_reference_polish_gives_35_digit_inverse(self):
        b = make_bond("0.0725", 2, date(2021, 3, 1), date(2034, 3, 1), DayCount.ACT_ACT_ICMA)
        fl = remaining_flows(b, SETTLE)
        y = Decimal("0.0813579")
        d = pr.ref_dirty_price(fl, y)
        y2 = pr.ref_yield_from_dirty(fl, d, 0.08)
        self.assertLess(abs(y2 - y), Decimal("1e-30"))

    # ---------------------------------------------------------------- risk
    def test_risk_matches_finite_differences(self):
        for b in random_bonds(40, 12):
            fb = compile_bond(b, SETTLE)
            y, h = 0.07, 1e-5
            p0 = pr.fast_dirty(fb, y)
            pu, pd = pr.fast_dirty(fb, y + h), pr.fast_dirty(fb, y - h)
            r = pr.fast_risk(fb, y)
            self.assertAlmostEqual(r["modified"], -(pu - pd) / (2 * h) / p0, delta=1e-6 * max(1, r["modified"]))
            self.assertAlmostEqual(r["convexity"], (pu - 2 * p0 + pd) / h ** 2 / p0, delta=1e-3 * max(1, r["convexity"]))
            self.assertAlmostEqual(r["dv01"], -(pu - pd) / (2 * h) * 1e-4, delta=1e-8)

    def test_zero_coupon_duration_equals_maturity(self):
        b = make_bond("0", 2, date(2026, 1, 15), date(2031, 1, 15))
        s = date(2026, 1, 15)
        r = pr.fast_risk(compile_bond(b, s), 0.08)
        self.assertAlmostEqual(r["macaulay"], 5.0, places=12)
        self.assertAlmostEqual(r["modified"], 5.0 / 1.04, places=12)
        self.assertAlmostEqual(price_from_yield(b, s, 0.08, False).dirty, 100 / 1.04 ** 10, places=10)

    def test_macaulay_bounded_by_time_to_maturity(self):
        for b in random_bonds(100, 13):
            fb = compile_bond(b, SETTLE)
            r = pr.fast_risk(fb, 0.06)
            self.assertGreater(r["macaulay"], 0)
            self.assertLessEqual(r["macaulay"], fb.exps[-1] / fb.f + 1e-12)

    # ---------------------------------------------------------------- edge cases
    def test_single_remaining_period(self):
        b = make_bond("0.08", 2, date(2026, 1, 15), date(2027, 1, 15))
        s = date(2026, 9, 1)
        fl = remaining_flows(b, s)
        self.assertEqual(len(fl.amounts), 1)
        expect = 104.0 / (1 + 0.1 / 2) ** float(fl.w)
        self.assertAlmostEqual(price_from_yield(b, s, 0.1, False).dirty, expect, places=12)

    def test_settlement_on_or_after_maturity_and_before_issue_rejected(self):
        b = make_bond()
        for s in (b.maturity_date, b.maturity_date + timedelta(days=1)):
            with self.assertRaises(ValueError):
                price_from_yield(b, s, 0.05)
        with self.assertRaises(ValueError):
            price_from_yield(b, b.issue_date - timedelta(days=1), 0.05)

    def test_day_before_maturity(self):
        b = make_bond()
        q = price_from_yield(b, b.maturity_date - timedelta(days=1), 0.06)
        self.assertGreater(q.dirty, 100)
        self.assertLess(q.dirty, 104)

    def test_short_first_stub_accrual_and_cashflow(self):
        b = make_bond("0.08", 2, date(2026, 3, 1), date(2030, 1, 15), DayCount.ACT_ACT_ICMA)
        fl0 = remaining_flows(b, date(2026, 3, 1))
        self.assertEqual(fl0.accrued, 0)
        days = (date(2026, 7, 15) - date(2026, 3, 1)).days            # 136
        self.assertEqual(days, 136)
        self.assertLess(abs(fl0.amounts[0] - Decimal(100) * Decimal("0.08") * Decimal(days) / (2 * Decimal(181))),
                        Decimal("1e-25"))
        self.assertLess(fl0.amounts[0], Decimal(4))
        self.assertLess(abs(price_from_yield(b, date(2026, 3, 1), 0.08, False).clean - 100.0), 0.2)

    def test_extreme_inputs_rejected_or_finite(self):
        b = make_bond()
        for y in (float("nan"), float("inf")):
            with self.assertRaises((ValueError, OverflowError)):
                v = price_from_yield(b, date(2026, 1, 15), y)
                if not math.isfinite(v.dirty):
                    raise ValueError("non-finite")
        with self.assertRaises(ValueError):
            clean_to_yield(b, date(2026, 1, 15), -5.0)
        with self.assertRaises(ValueError):
            clean_to_yield(b, date(2026, 1, 15), 1e-12)          # needs a yield above 1e7
        with self.assertRaises(ValueError):
            clean_to_yield(b, date(2026, 1, 15), float("nan"))
        # very large prices are attainable (y -> -f), and must round-trip rather than fail
        big = clean_to_yield(b, date(2026, 1, 15), 1e12)
        self.assertLess(big, -1.0)
        self.assertLess(abs(yield_to_clean(b, date(2026, 1, 15), big) / 1e12 - 1), 1e-9)

    def test_term_sheet_validation(self):
        from yubi_bond import Bond
        with self.assertRaises(TypeError):
            Bond("x", 0.05, 2, date(2020, 1, 1), date(2030, 1, 1), DayCount.ACT_360)
        with self.assertRaises(ValueError):
            make_bond(coupon="1.5")
        with self.assertRaises(ValueError):
            make_bond(f=3)
        with self.assertRaises(ValueError):
            make_bond(issue=date(2030, 1, 1), mat=date(2020, 1, 1))

    # ---------------------------------------------------------------- determinism
    def test_batch_is_order_preserving_and_permutation_invariant(self):
        bonds = random_bonds(150, 21)
        rng = random.Random(4)
        ys = [rng.uniform(0.02, 0.12) for _ in bonds]
        base = price_batch(bonds, SETTLE, ys, with_risk=True)
        idx = list(range(len(bonds))); rng.shuffle(idx)
        shuffled = price_batch([bonds[i] for i in idx], SETTLE, [ys[i] for i in idx], with_risk=True)
        for pos, i in enumerate(idx):
            self.assertEqual(shuffled[pos], base[i])               # bit-identical

    def test_cache_state_does_not_change_results(self):
        bonds = random_bonds(100, 22)
        ys = [0.05 + 0.0007 * i for i in range(100)]
        a = price_batch(bonds, SETTLE, ys, True)
        remaining_flows.cache_clear(); compile_bond.cache_clear()
        b = price_batch(bonds, SETTLE, ys, True)
        self.assertEqual(a, b)

    def test_independent_of_global_decimal_context(self):
        b = make_bond("0.0725", 2, date(2021, 3, 1), date(2034, 3, 1), DayCount.ACT_ACT_ICMA)
        remaining_flows.cache_clear()
        ref1 = reference_quote(b, SETTLE, Decimal("0.081"))["dirty"]
        saved = getcontext().copy()
        try:
            getcontext().prec = 5
            getcontext().rounding = "ROUND_DOWN"
            remaining_flows.cache_clear()
            ref2 = reference_quote(b, SETTLE, Decimal("0.081"))["dirty"]
        finally:
            getcontext().prec = saved.prec
            getcontext().rounding = saved.rounding
        self.assertEqual(ref1, ref2)

    def test_business_day_adjustment_changes_payment_date_not_accrual(self):
        from yubi_bond import Calendar
        hol = frozenset({date(2027, 1, 15)})
        b = make_bond("0.08", 2, date(2020, 1, 15), date(2030, 1, 15), bdc=B.FOLLOWING, cal=Calendar(hol))
        fl = remaining_flows(b, date(2026, 12, 7))
        self.assertEqual(fl.pay_dates[0], date(2027, 1, 18))        # Fri holiday -> Mon (16/17 weekend)
        self.assertEqual(fl.w, price_w := fl.w)
        b2 = make_bond("0.08", 2, date(2020, 1, 15), date(2030, 1, 15), bdc=B.UNADJUSTED)
        self.assertEqual(remaining_flows(b2, date(2026, 12, 7)).accrued, fl.accrued)


if __name__ == "__main__":
    unittest.main()
