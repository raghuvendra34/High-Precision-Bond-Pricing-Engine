"""Deterministically generate synthetic order flow with a KNOWN elasticity (-1.8) so the fit can be
validated end-to-end. Usage: python scripts/gen_sample_orders.py > data/sample_orders.json"""
import json, math, random

TRUE_E = -1.8
rng = random.Random(7)
rows = []
for i in range(40):
    y = 0.088 + 0.0008 * i + rng.uniform(-0.0002, 0.0002)
    rows.append(round(y, 6))
out = {"_note": "synthetic order flow, generated with true demand elasticity -1.8 and lognormal noise sd 0.01",
       "isin": "SAMPLE-CORP-A-2030", "true_elasticity_for_validation": TRUE_E, "yields": rows, "_seed": 7}
# quantities need prices; the generator uses the same engine so the data is internally consistent
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from yubi_bond.loaders import load_bonds
from yubi_bond import yield_to_clean
settle, bonds, _ = load_bonds(os.path.join(os.path.dirname(__file__), "..", "data", "sample_bonds.json"))
bond = next(b for b in bonds if b.isin == out["isin"])
qty = []
for y in rows:
    p = yield_to_clean(bond, settle, y)
    qty.append(round(5e6 * (p / 100.0) ** TRUE_E * math.exp(rng.gauss(0, 0.01)), 2))
out["quantities"] = qty
print(json.dumps(out, indent=1))
