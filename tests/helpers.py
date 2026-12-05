import random
from datetime import date, timedelta
from decimal import Decimal

import _setup  # noqa: F401
from yubi_bond import Bond, BusinessDayConvention, Calendar, DayCount


def make_bond(coupon="0.06", f=2, issue=date(2020, 1, 15), mat=date(2030, 1, 15),
              dc=DayCount.THIRTY_360_US, bdc=BusinessDayConvention.UNADJUSTED, eom=False,
              red="100", cal=None, isin="T"):
    return Bond(isin, Decimal(coupon), f, issue, mat, dc, bdc, Decimal(red), eom, cal or Calendar())


def random_bonds(n, seed=0, anchor=date(2026, 12, 7)):
    """Randomised term sheets across every convention; settlement is always valid."""
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        f = rng.choice((1, 2, 4, 12))
        issue = anchor - timedelta(days=rng.randint(0, 3000))
        mat = date(anchor.year + rng.randint(1, 25), rng.randint(1, 12), rng.randint(1, 28))
        hol = frozenset(anchor + timedelta(days=rng.randint(-100, 9000)) for _ in range(40))
        out.append(Bond(f"R{len(out)}", Decimal(rng.randint(0, 1400)) / 10000, f, issue, mat,
                        rng.choice(list(DayCount)), rng.choice(list(BusinessDayConvention)),
                        Decimal(100), False, Calendar(hol)))
    return out
