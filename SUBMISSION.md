# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Raghuvendra Kumar
**Institution & Roll Identifier:** Vellore Institute of Technology, Bhopal | 23BAI11036
**GitHub Repository Link:** https://github.com/raghuvendra34/yubi-challenge-23BAI11036
**Target Commit Hash:** `<PASTE 7-40 CHAR SHA>`

## 1. Problem Definition
Price fixed-rate bonds deterministically and quickly from term sheets (coupon, frequency, day count, business-day rule, end-of-month, stubs) and market data (yield or zero curve): prices, accrued, yield, risk, elasticity. "Elasticity" is ambiguous, so I implement both demand elasticity and price-yield elasticity.

## 2. Solution Approach with Use Case
1. User supplies term sheet, settlement date and a yield, clean price, or zero curve.
2. Engine builds the schedule, remaining flows and accrued once per (bond, settlement), memoised.
3. It returns prices, accrued, duration, convexity, DV01; yield from price; or z-spread over the curve.
4. Order flow (yield, size) is converted to prices and fitted to give elasticity, a bootstrap CI and a revenue hint.

**Trade-off:** two engines. A 50-digit Decimal reference is the oracle; a float64 closed form is the hot path. Float alone has no ground truth; Decimal alone is too slow. Parity is tested.

## 3. User Interface Design
Single-page web UI (`make ui`, standard library only): editable term sheet, yield or price input, risk cards, price-yield chart, cash-flow table, parity line against the Decimal reference, and an elasticity tab. Output uses `textContent` only, with a strict CSP and a 64 KB body cap. A CLI report is also provided.

## 4. System Architecture & Technical Approach
- **Formulation:** `P = Σ CF_k (1+y/f)^-(w+k)`, `w=(1-α)·s`, α = elapsed fraction of the current period under the day count, accrued = coupon·α.
- **Fast path:** geometric series gives O(1) pricing, using `expm1/log1p` for stability near y=0.
- **Yield:** bracketed Newton with bisection fallback. P is strictly decreasing and convex on y > −f, so the root is unique.
- **Curve:** log-linear discount factors, flat extrapolation, z-spread by bisection.
- **Elasticity:** OLS on ln Q = a + ε ln P, seeded bootstrap.
- **Stack:** standard library only; nothing to pin or drift.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed:** price strictly decreasing and convex in yield; par bond = 100 on coupon dates; fast = reference within 1e-9; price↔yield round trip; results bit-identical under input permutation, cache clearing and hostile global `decimal` settings; no discontinuity across a coupon date; accrued monotone and bounded.

**Tested edges:** settlement at/after maturity or before issue, last period, short stubs, EOM/Feb-29, holiday roll, y ≤ −f, NaN/inf, unattainable prices, bad curves and bad inputs.

**Evidence:** 69 tests; an exact `Fraction` oracle agrees with the Decimal reference to <1e-40; 5/5 planted mutants detected. Caches memoise pure functions only, so sharding input is safe and order-preserving.

## 6. Empirical Benchmarks & Performance Metrics
Environment: MacBook Air, Python 3.9.6, single thread, 2,000 seeded random bonds across all conventions. Ranges are 3 runs.

| Metric | Result |
|---|---|
| Hot price throughput | 1.86 M/s (1.855–1.876) |
| Hot latency p50 / p99 | ≈458 ns / 0.54–0.58 µs |
| Risk per bond | 68–70 k/s |
| Yield solves | 23–24 k/s |
| Cold compile | 4.56–4.60 k bonds/s |
| Decimal reference | ≈1.09 ms/price, ≈2,000× slower |
| Max \|fast − reference\| | 3.4e-12 per 100 |
| Max yield round-trip error | 3.2e-14 |

Elasticity on synthetic data (true −1.8): estimate −1.79, 95% CI [−1.92, −1.65], n=40. Timings are wall-clock; max latency 7.8–12 µs (GC/OS jitter).

## 7. Trade-Off Analysis & Scalability Limits
**Trade-offs:** float speed vs Decimal exactness (bridged by parity tests); cache memory vs recompute; scope limited to fixed-rate and zero-coupon bonds; Python simplicity vs compiled speed.

**At 10×:**
- Cold compile (Decimal date maths, ≈4.5 k/s) bottlenecks first. Remedy: persistent cache keyed by term-sheet hash; Rust schedule generation.
- Hot pricing needs vectorisation or Rust/SIMD plus process sharding.
- Yield solving needs warm starts and vectorised Newton.
- LRU caches need bounded eviction or shared memory.

## 8. AI Assistance Audit Log
**Tools:** Claude (Anthropic) in claude.ai drafted code, tests and this report; every claim comes from executed code.

**Flaws found and fixed:**
1. **Overflow:** The first yield solver probed y = −f(1−1e-9). For a 30-year monthly bond, `g**-360` overflowed float64 (`OverflowError`), found by running the demo. Fix: treat overflow as +∞ and walk the lower bound from −f/2 toward −f.
2. **Decimal context leak:** I assumed `localcontext()` isolated precision. It copies the caller's rounding mode, so a global `ROUND_DOWN` changed the 49th digit. Found by a determinism test. Fix: an explicit `Context(prec=50, ROUND_HALF_EVEN, traps…)`.
3. **inf yield:** The price underflowed to 0, then the risk code divided by zero. Fix: finite-input guards.
4. **Test arithmetic:** The AI counted 135 days where 136 is correct; the test caught it.
