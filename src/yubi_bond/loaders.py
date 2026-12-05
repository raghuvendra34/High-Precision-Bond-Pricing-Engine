"""JSON loaders for term sheets, curves and order flow. Strict: unknown shapes raise."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .calendars import Calendar
from .curve import ZeroCurve
from .instruments import Bond


def load_bonds(path) -> tuple:
    raw = json.loads(Path(path).read_text())
    cals = {name: Calendar(frozenset(date.fromisoformat(d) for d in hol))
            for name, hol in raw.get("calendars", {}).items()}
    settle = date.fromisoformat(raw["settlement_date"])
    rows = raw["bonds"]
    bonds = [Bond.from_dict(r, cals) for r in rows]
    yields = [float(r["market_yield"]) for r in rows]
    return settle, bonds, yields


def load_curve(path) -> ZeroCurve:
    raw = json.loads(Path(path).read_text())
    return ZeroCurve(date.fromisoformat(raw["valuation_date"]),
                     tuple(float(t) for t in raw["tenors"]),
                     tuple(float(z) for z in raw["zero_rates"]))


def load_orders(path) -> dict:
    return json.loads(Path(path).read_text())
