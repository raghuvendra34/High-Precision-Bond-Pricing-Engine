"""One fully-specified Decimal context used by every exact computation.

`decimal.localcontext()` with no argument COPIES the caller's current context, so a caller that had
changed rounding mode or traps would silently change results. Passing an explicit Context removes
that dependency on ambient state.
"""
from decimal import (ROUND_HALF_EVEN, Context, DivisionByZero, InvalidOperation, Overflow,
                     localcontext)

PREC = 50
EXACT = Context(prec=PREC, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999, capitals=1,
                clamp=0, flags=[], traps=[InvalidOperation, DivisionByZero, Overflow])


def exact_ctx():
    return localcontext(EXACT)
