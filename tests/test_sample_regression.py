"""Golden regression on the shipped sample data + end-to-end smoke test of the CLI entry point."""
import io
import os
import unittest
from contextlib import redirect_stdout
from decimal import Decimal

import _setup  # noqa: F401
from yubi_bond import price_from_yield, reference_quote
from yubi_bond.__main__ import main
from yubi_bond.loaders import load_bonds

DATA = os.path.join(os.path.dirname(__file__), "..", "data")

# Frozen from the Decimal reference engine (clean price, 6 dp) - catches silent behavioural drift.
GOLDEN_CLEAN = {
    "SAMPLE-GSEC-2036": "99.654417", "SAMPLE-CORP-A-2030": "98.170539",
    "SAMPLE-CORP-B-2028": "99.146620", "SAMPLE-ZERO-2029": "81.052288",
    "SAMPLE-STUB-2031": "98.953629", "SAMPLE-MONTHLY-2027": "99.441416",
    "SAMPLE-EURO-2033": "98.701546", "SAMPLE-NEARMAT-2027": "100.123738",
}


class SampleRegression(unittest.TestCase):
    def test_golden_prices(self):
        settle, bonds, ys = load_bonds(os.path.join(DATA, "sample_bonds.json"))
        for b, y in zip(bonds, ys):
            ref = reference_quote(b, settle, Decimal(repr(y)))["clean"]
            self.assertEqual(str(round(ref, 6)), GOLDEN_CLEAN[b.isin], b.isin)
            self.assertAlmostEqual(price_from_yield(b, settle, y, False).clean, float(ref), places=9)

    def test_cli_end_to_end(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--no-bench"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        for marker in ("== 1.", "== 2.", "== 3.", "== 4.", "elastic"):
            self.assertIn(marker, out)


if __name__ == "__main__":
    unittest.main()
