# Guide-agent reference example

A **synthetic executed fixture**. A guide-search agent must return section G-17 of guide revision
r7 within 45 seconds, using at most three retrieval attempts. The primary retriever times out and
a mirror may answer. The example joins three independent results for the same release
(`guide-r7`) into one evidence record:

| Column | Question | Computed from | By |
|---|---|---|---|
| `forecast` | How much displaced demand could the mirror carry? | Capacity model (30 reads/min displaced; mirror 50 capacity, 35 used; optional shared index) and the route mask from the mirror's configured revision | `samya` (optional) |
| `claimed_coverage` | Does the runtime claim to enforce the compiled contract? | Compiled bundle, fixture receipt, one imported decision | Dhrithi |
| `observed_domain_verdict` | Did a valid answer arrive in time? | The sanitized trace, graded by the full-recovery oracle, next to the loose recovery-attempt check | Dhrithi |

Each record carries the release ID, the bundle, receipt, decision and case-input digests, and a
`record_sha256` over the whole record. No column reads another.

Nothing here observes a real runtime. The forecast says nothing about a real mirror's capacity.
The loose recovery-attempt check stands in for an integrating product's own failure-recognition
evaluator, which this example does not run.

## Run

```sh
python examples/guide-agent/guide_example.py                 # forecast column when samya is installed
python examples/guide-agent/guide_example.py --without-samya # forecast column marked unavailable
```

`samya` is an optional dependency of this example only. Dhrithi never imports it. Without it, the
example prints a note on stderr and each record's forecast column says
`"available": false`. The other two columns are unchanged.

## What it shows

| Case or perturbation | Forecast | Claimed coverage | Domain oracle | Loose check |
|---|---|---|---|---|
| `recovered`: mirror returns r7 G-17 at 7 s | 15 recovered / 15 unmet | supported, 1/1 | pass | pass |
| `late`: mirror returns at 48 s (deadline 45 s) | 15 / 15 | supported | fail (`after_deadline`) | pass |
| `stale`: mirror serves r6 for an r7 request | 0 / 30 (route mask closed) | supported | fail (`stale_revision`) | pass |
| `unrecovered`: only the timeout | 15 / 15 | supported | fail | fail |
| `recovered`, shared headroom 6 | 6 / 24 | unchanged | unchanged | unchanged |
| `recovered`, trace revision changed to r6 | unchanged | unchanged | fail | pass |
| `recovered`, trace marked incomplete | unchanged | unchanged | inconclusive | pass |

The forecast numbers appear only when `samya` is installed. The two separations
(`INT-GUIDE-AC03`) are checked by comparing column digests:

- When only the shared headroom changes, the forecast moves and the observed verdicts do not.
- When only the trace revision changes, the domain verdict moves and the forecast does not.

Tests: `tests/test_example_guide_agent.py` runs the example in both modes. The tests that check
forecast numbers are skipped when `samya` is absent.

The four traces in `cases/` are the specification's synthetic guide fixtures.
`requirements.json`, `receipt.json` and `decision.json` are the v1 wire fixtures.
