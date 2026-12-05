import unittest
from datetime import date

import _setup  # noqa: F401
from yubi_bond import BusinessDayConvention as B, Calendar
from yubi_bond.schedule import build_schedule
from helpers import random_bonds


class ScheduleTests(unittest.TestCase):
    def test_regular_semiannual(self):
        p = build_schedule(date(2020, 1, 15), date(2022, 1, 15), 2, B.UNADJUSTED, Calendar())
        self.assertEqual([x.accrual_end for x in p],
                         [date(2020, 7, 15), date(2021, 1, 15), date(2021, 7, 15), date(2022, 1, 15)])
        self.assertTrue(all(x.is_regular for x in p))

    def test_short_first_stub(self):
        p = build_schedule(date(2020, 3, 1), date(2022, 1, 15), 2, B.UNADJUSTED, Calendar())
        self.assertFalse(p[0].is_regular)
        self.assertEqual(p[0].accrual_start, date(2020, 3, 1))
        self.assertEqual(p[0].ref_start, date(2020, 1, 15))
        self.assertTrue(all(x.is_regular for x in p[1:]))

    def test_eom_snaps_to_month_end_including_leap(self):
        p = build_schedule(date(2024, 2, 29), date(2028, 2, 29), 4, B.UNADJUSTED, Calendar(), eom=True)
        ends = [x.accrual_end for x in p]
        self.assertIn(date(2027, 11, 30), ends)
        self.assertIn(date(2027, 2, 28), ends)
        self.assertEqual(ends[-1], date(2028, 2, 29))

    def test_no_day_drift_without_eom(self):
        p = build_schedule(date(2020, 1, 1), date(2025, 8, 31), 12, B.UNADJUSTED, Calendar())
        self.assertEqual(p[-1].ref_start, date(2025, 7, 31))
        self.assertEqual(p[-2].ref_start, date(2025, 6, 30))   # clamped, but 31st restored next month
        self.assertEqual(p[-3].ref_start, date(2025, 5, 31))

    def test_eom_requires_month_end_maturity(self):
        with self.assertRaises(ValueError):
            build_schedule(date(2020, 1, 1), date(2025, 8, 30), 2, B.UNADJUSTED, Calendar(), eom=True)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            build_schedule(date(2020, 1, 1), date(2020, 1, 1), 2, B.UNADJUSTED, Calendar())
        with self.assertRaises(ValueError):
            build_schedule(date(2020, 1, 1), date(2025, 1, 1), 3, B.UNADJUSTED, Calendar())

    def test_business_day_conventions(self):
        sat = date(2026, 8, 29)       # Saturday, month-end is Mon 31st
        cal = Calendar()
        self.assertEqual(cal.adjust(sat, B.FOLLOWING), date(2026, 8, 31))
        self.assertEqual(cal.adjust(sat, B.PRECEDING), date(2026, 8, 28))
        self.assertEqual(cal.adjust(sat, B.UNADJUSTED), sat)
        sat2 = date(2026, 1, 31)      # Saturday at month end: following would cross the month
        self.assertEqual(cal.adjust(sat2, B.FOLLOWING), date(2026, 2, 2))
        self.assertEqual(cal.adjust(sat2, B.MODIFIED_FOLLOWING), date(2026, 1, 30))

    def test_holidays_roll(self):
        cal = Calendar(frozenset({date(2026, 12, 25), date(2026, 12, 28)}))
        self.assertEqual(cal.adjust(date(2026, 12, 25), B.FOLLOWING), date(2026, 12, 29))
        self.assertEqual(cal.add_business_days(date(2026, 12, 24), 1), date(2026, 12, 29))

    def test_structural_invariants_on_random_term_sheets(self):
        for b in random_bonds(400, seed=11):
            p = build_schedule(b.issue_date, b.maturity_date, b.frequency, b.bdc, b.calendar, b.eom)
            self.assertEqual(p[-1].accrual_end, b.maturity_date)
            self.assertEqual(p[0].accrual_start, b.issue_date)
            self.assertTrue(all(x.accrual_start < x.accrual_end for x in p))
            for x, y in zip(p, p[1:]):                       # contiguous, strictly increasing
                self.assertEqual(x.accrual_end, y.accrual_start)
            self.assertTrue(all(x.is_regular for x in p[1:]))
            self.assertTrue(all(b.calendar.is_business_day(x.payment_date) or
                                b.bdc is B.UNADJUSTED for x in p))


if __name__ == "__main__":
    unittest.main()
