import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date

import _setup  # noqa: F401
from yubi_bond import price_from_yield
from yubi_bond.loaders import load_bonds
from yubi_bond.web import STATIC, make_server
import os

DATA = os.path.join(os.path.dirname(__file__), "..", "data")
BOND = {"isin": "X", "coupon_pct": "7.05", "frequency": 2, "issue_date": "2016-06-18",
        "maturity_date": "2036-06-18", "day_count": "30/360US", "bdc": "MODIFIED_FOLLOWING",
        "calendar": "IN_ILLUSTRATIVE"}


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def post(self, path, obj, raw=None):
        data = raw if raw is not None else json.dumps(obj).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_index_and_sample(self):
        with urllib.request.urlopen(self.base + "/", timeout=10) as r:
            body = r.read().decode()
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertIn("<title>Bond Pricing Engine</title>", body)
        with urllib.request.urlopen(self.base + "/api/sample", timeout=10) as r:
            self.assertEqual(len(json.loads(r.read())["bonds"]), 8)

    def test_ui_never_injects_html(self):
        html = (STATIC / "index.html").read_text()
        for banned in ("innerHTML", "outerHTML", "document.write", "eval("):
            self.assertNotIn(banned, html)

    def test_price_matches_engine_exactly(self):
        settle, bonds, ys = load_bonds(os.path.join(DATA, "sample_bonds.json"))
        code, r = self.post("/api/price", {"bond": BOND, "settlement": "2026-12-07", "mode": "yield", "value": "7.10"})
        self.assertEqual(code, 200)
        direct = price_from_yield(bonds[0], settle, 0.071)
        self.assertEqual(r["clean"], direct.clean)
        self.assertEqual(r["accrued"], direct.accrued)
        self.assertLess(r["parity_abs_diff"], 1e-9)
        self.assertEqual(len(r["cashflows"]), 20)

    def test_price_mode_round_trips_yield(self):
        _, a = self.post("/api/price", {"bond": BOND, "settlement": "2026-12-07", "mode": "yield", "value": "8.25"})
        _, b = self.post("/api/price", {"bond": BOND, "settlement": "2026-12-07", "mode": "price", "value": repr(a["clean"])})
        self.assertAlmostEqual(b["ytm_pct"], 8.25, places=8)

    def test_bad_input_is_400_with_readable_message(self):
        cases = [
            ({"bond": dict(BOND, coupon_pct="abc"), "settlement": "2026-12-07", "mode": "yield", "value": "7"}, "invalid number"),
            ({"bond": BOND, "settlement": "2040-01-01", "mode": "yield", "value": "7"}, "matured"),
            ({"bond": BOND, "settlement": "2026-12-07", "mode": "yield", "value": "nan"}, "finite"),
            ({"bond": BOND, "settlement": "2026-12-07", "mode": "zzz", "value": "7"}, "mode"),
            ({"bond": {"isin": "X"}, "settlement": "2026-12-07", "mode": "yield", "value": "7"}, "missing"),
            ({"bond": dict(BOND, frequency=3), "settlement": "2026-12-07", "mode": "yield", "value": "7"}, "frequency"),
        ]
        for payload, needle in cases:
            code, r = self.post("/api/price", payload)
            self.assertEqual(code, 400, payload)
            self.assertIn(needle, r["error"])
            self.assertNotIn("Traceback", r["error"])

    def test_transport_edges(self):
        self.assertEqual(self.post("/api/price", None, raw=b"{not json")[0], 400)
        self.assertEqual(self.post("/api/price", None, raw=b"[1,2]")[0], 400)
        self.assertEqual(self.post("/api/price", None, raw=b'{"a":"' + b"x" * 70000 + b'"}')[0], 413)
        self.assertEqual(self.post("/api/nope", {})[0], 404)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.base + "/../../etc/passwd", timeout=10)
        self.assertEqual(cm.exception.code, 404)

    def test_elasticity_endpoint(self):
        with open(os.path.join(DATA, "sample_orders.json")) as fh:
            orders = json.load(fh)
        bond = {"isin": "A", "coupon_pct": "9.25", "frequency": 1, "issue_date": "2025-03-15",
                "maturity_date": "2030-03-15", "day_count": "ACT/ACT ICMA", "calendar": "IN_ILLUSTRATIVE"}
        code, r = self.post("/api/elasticity", {"bond": bond, "settlement": "2026-12-07",
                            "yields": [y * 100 for y in orders["yields"]], "quantities": orders["quantities"]})
        self.assertEqual(code, 200)
        self.assertLess(abs(r["elasticity"] - (-1.8)), 0.15)
        self.assertEqual(r["regime"], "elastic")
        code, r = self.post("/api/elasticity", {"bond": bond, "settlement": "2026-12-07",
                            "yields": [9, 9.1], "quantities": [1, 2]})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
