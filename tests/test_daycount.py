import unittest
from datetime import date
from decimal import Decimal

import _setup  # noqa: F401
from yubi_bond import DayCount, year_fraction
from yubi_bond.daycount import days_30_360_us, days_30e_360


class DayCountTests(unittest.TestCase):
    def test_act_act_isda_known_value(self):
        # 1 Nov 2003 -> 1 May 2004 = 61/365 + 121/366 (ISDA definition)
        v = year_fraction(DayCount.ACT_ACT_ISDA, date(2003, 11, 1), date(2004, 5, 1))
        self.assertAlmostEqual(float(v), 61 / 365 + 121 / 366, places=15)
        self.assertEqual(round(float(v), 6), 0.497724)

    def test_act_act_isda_multi_year_is_exact_integer_years(self):
        self.assertEqual(year_fraction(DayCount.ACT_ACT_ISDA, date(2020, 1, 1), date(2025, 1, 1)), Decimal(5))

    def test_act_360_and_365f(self):
        a, b = date(2024, 1, 1), date(2024, 7, 1)
        self.assertLess(abs(year_fraction(DayCount.ACT_360, a, b) - Decimal(182) / Decimal(360)), Decimal("1e-25"))
        self.assertLess(abs(year_fraction(DayCount.ACT_365F, a, b) - Decimal(182) / Decimal(365)), Decimal("1e-25"))

    def test_30_360_us_rules(self):
        self.assertEqual(days_30_360_us(date(2020, 1, 31), date(2020, 3, 31)), 60)
        self.assertEqual(days_30_360_us(date(2021, 2, 28), date(2021, 3, 31)), 30)   # Feb-end -> 30
        self.assertEqual(days_30_360_us(date(2020, 2, 29), date(2021, 2, 28)), 360)  # both Feb-end
        self.assertEqual(days_30_360_us(date(2020, 1, 30), date(2020, 1, 31)), 0)    # D2=31, D1=30 -> 30

    def test_30e_360_rules(self):
        self.assertEqual(days_30e_360(date(2020, 1, 31), date(2020, 2, 29)), 29)
        self.assertEqual(days_30e_360(date(2020, 1, 31), date(2020, 3, 31)), 60)

    def test_icma_needs_reference_period(self):
        with self.assertRaises(ValueError):
            year_fraction(DayCount.ACT_ACT_ICMA, date(2026, 1, 15), date(2026, 4, 15))
        v = year_fraction(DayCount.ACT_ACT_ICMA, date(2026, 1, 15), date(2026, 4, 15),
                          date(2026, 1, 15), date(2026, 7, 15), 2)
        self.assertLess(abs(v - Decimal(90) / Decimal(362)), Decimal("1e-25"))

    def test_full_regular_icma_period_is_exactly_one_over_f(self):
        for f, months in ((1, 12), (2, 6), (4, 3), (12, 1)):
            a = date(2024, 1, 31)
            b = date(2024 + (a.month - 1 + months) // 12, (a.month - 1 + months) % 12 + 1, 28)
            v = year_fraction(DayCount.ACT_ACT_ICMA, a, b, a, b, f)
            self.assertLess(abs(v * f - Decimal(1)), Decimal("1e-25"))

    def test_zero_length_and_reversed(self):
        d = date(2026, 1, 1)
        for dc in (DayCount.ACT_360, DayCount.ACT_365F, DayCount.THIRTY_360_US, DayCount.ACT_ACT_ISDA):
            self.assertEqual(year_fraction(dc, d, d), 0)
            with self.assertRaises(ValueError):
                year_fraction(dc, date(2026, 1, 2), d)

    def test_additivity_for_actual_conventions(self):
        a, m, b = date(2023, 3, 1), date(2024, 6, 30), date(2026, 11, 20)
        for dc in (DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA):
            self.assertAlmostEqual(float(year_fraction(dc, a, m) + year_fraction(dc, m, b)),
                                   float(year_fraction(dc, a, b)), places=14)


if __name__ == "__main__":
    unittest.main()
