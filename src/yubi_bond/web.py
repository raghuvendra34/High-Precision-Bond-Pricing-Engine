"""Minimal web UI + JSON API on the standard library only.

    python -m yubi_bond.web [--host 127.0.0.1] [--port 8000]

The UI is a thin client: every number comes from the same engine the tests exercise.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .calendars import Calendar
from .elasticity import demand_elasticity_from_yield_quotes
from .engine import clean_to_yield, price_from_yield, reference_quote, yield_to_clean
from .flows import remaining_flows
from .instruments import Bond
from .loaders import load_orders

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 64 * 1024
USER_ERRORS = (KeyError, ValueError, TypeError, ArithmeticError)


def _calendars() -> dict:
    raw = json.loads((ROOT / "data" / "sample_bonds.json").read_text())
    return {n: Calendar(frozenset(date.fromisoformat(d) for d in h))
            for n, h in raw.get("calendars", {}).items()}


def api_sample() -> dict:
    raw = json.loads((ROOT / "data" / "sample_bonds.json").read_text())
    orders = load_orders(ROOT / "data" / "sample_orders.json")
    return {"settlement": raw["settlement_date"], "bonds": raw["bonds"],
            "calendars": sorted(raw.get("calendars", {})), "orders": orders}


def _bond(d: dict) -> Bond:
    d = dict(d)
    if "coupon_pct" in d:                                   # keep decimal-exact: never via binary float
        d["coupon_rate"] = str(Decimal(str(d.pop("coupon_pct"))) / Decimal(100))
    return Bond.from_dict(d, _calendars())


def _finite(x: float, name: str) -> float:
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"{name} must be a finite number")
    return x


def api_price(p: dict) -> dict:
    bond = _bond(p["bond"])
    settle = date.fromisoformat(p["settlement"])
    value = _finite(p["value"], "value")
    if p.get("mode") == "yield":
        ytm = value / 100.0
    elif p.get("mode") == "price":
        ytm = clean_to_yield(bond, settle, value)
    else:
        raise ValueError("mode must be 'yield' or 'price'")
    q = price_from_yield(bond, settle, ytm)
    ref = reference_quote(bond, settle, Decimal(repr(ytm)))
    fl = remaining_flows(bond, settle)
    ys = [ytm + (i - 20) * 0.0025 for i in range(41)]
    ys = [y for y in ys if y > -bond.frequency * 0.9]
    return {
        "ytm_pct": ytm * 100, "clean": q.clean, "dirty": q.dirty, "accrued": q.accrued,
        "macaulay": q.macaulay, "modified": q.modified, "convexity": q.convexity,
        "dv01": q.dv01, "yield_elasticity": q.yield_elasticity,
        "ref_clean": str(round(ref["clean"], 12)),
        "parity_abs_diff": abs(q.clean - float(ref["clean"])),
        "cashflows": [{"date": d.isoformat(), "amount": float(a)}
                      for a, d in zip(fl.amounts, fl.pay_dates)],
        "curve": [{"y": y * 100, "p": yield_to_clean(bond, settle, y)} for y in ys],
    }


def api_elasticity(p: dict) -> dict:
    bond = _bond(p["bond"])
    settle = date.fromisoformat(p["settlement"])
    ys = [_finite(v, "yield") / 100.0 for v in p["yields"]]
    qs = [_finite(v, "quantity") for v in p["quantities"]]
    if len(ys) > 5000:
        raise ValueError("too many observations (max 5000)")
    f = demand_elasticity_from_yield_quotes(bond, settle, ys, qs)
    return {"elasticity": f.elasticity, "ci_low": f.ci_low, "ci_high": f.ci_high,
            "r_squared": f.r_squared, "std_error": f.std_error, "n": f.n,
            "regime": f.regime, "hint": f.revenue_hint}


ROUTES = {"/api/price": api_price, "/api/elasticity": api_elasticity}
HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
           "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                      "script-src 'self' 'unsafe-inline'"}


class Handler(BaseHTTPRequestHandler):
    server_version = "yubi-bond"

    def log_message(self, fmt, *args):  # quiet by default
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, allow_nan=False).encode(), "application/json")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/sample":
            self._json(200, api_sample())
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        fn = ROUTES.get(self.path)
        if fn is None:
            return self._json(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._json(400, {"error": "bad Content-Length"})
        if n <= 0 or n > MAX_BODY:
            return self._json(413 if n > MAX_BODY else 400, {"error": "body size not accepted"})
        try:
            payload = json.loads(self.rfile.read(n))
            if not isinstance(payload, dict):
                raise ValueError("JSON object expected")
            self._json(200, fn(payload))
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid JSON"})
        except ArithmeticError:
            self._json(400, {"error": "invalid number in input"})
        except KeyError as e:
            self._json(400, {"error": f"missing field {e}"})
        except USER_ERRORS as e:
            self._json(400, {"error": str(e)})
        except Exception:                                    # never leak internals
            self._json(500, {"error": "internal error"})


def make_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="yubi_bond.web")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)
    srv = make_server(a.host, a.port)
    print(f"Bond pricing UI on http://{a.host if a.host != '0.0.0.0' else 'localhost'}:{a.port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
