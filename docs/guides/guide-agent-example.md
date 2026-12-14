---
title: "Guide-agent example"
description: "The repository's end-to-end example: four synthetic cases of a guide-search agent, each turned into one evidence record with three independent columns."
---

# The guide-agent reference example

`examples/guide-agent/` in the repository is not shipped in the wheel. It is a **synthetic
executed fixture**, built from four frozen guide traces, the v1 contract, receipt and decision
fixtures, and an optional capacity projection.

## The story

A guide-search agent must return section G-17 of guide revision r7 within 45 seconds, using at most three
retrieval attempts. The primary retriever times out and a mirror may answer. Four cases are recorded: the mirror
answers in time (`recovered`), answers after the deadline (`late`), serves the old revision r6 (`stale`), or never
answers (`unrecovered`). Three perturbations of the recovered case change one input each.

![The guide-agent example run end to end: seven evidence records, with claimed coverage supported in all of them and the domain oracle telling the cases apart](../assets/flows/guide-agent.svg)

## Run it

```sh
python examples/guide-agent/guide_example.py                 # forecast column when samya is installed
python examples/guide-agent/guide_example.py --without-samya # forecast column marked unavailable
```

The example writes one JSON document with all seven records. To read the columns side by side,
[`examples/guide_agent_summary.py`](../../examples/guide_agent_summary.py) runs it without `samya` and prints one
line per record:

<!-- expected: guide_agent_summary.py -->
```text
label: synthetic executed fixture
record               coverage   oracle        loose  record_sha256
cases
  late               supported  fail          pass   135e36bb52f7...
  recovered          supported  pass          pass   88848e982764...
  stale              supported  fail          pass   323c1451533f...
  unrecovered        supported  fail          fail   162cdd7c950b...
perturbations
  end_marker_missing supported  inconclusive  pass   aee728e1aeb6...
  shared_headroom_6  supported  pass          pass   87f63357761c...
  trace_revision_r6  supported  fail          pass   4ef3232be72a...
forecast column available: false
```

- `coverage` is `claimed_coverage.status`: the same bundle and receipt in every record, so `supported` throughout.
- `oracle` is the full-recovery domain oracle. Only the recovered case, and the perturbation that only changes the
  forecast's shared headroom, pass. `late` and `stale` fail; a trace marked incomplete (`end_marker_missing`) is
  `inconclusive`, not a pass.
- `loose` is the loose recovery-attempt check. It passes the late and stale answers, which is why it is shown
  next to the oracle and never used as the verdict.
- Each record has its own `record_sha256`.

## The columns

Each evidence record has the release ID, the bundle, receipt, decision and case-input digests,
`record_sha256`, and three columns that never read each other:

| Column | Computed from | By |
| --- | --- | --- |
| `forecast` | Capacity model and the route mask from the mirror's configured guide revision | the optional `samya` package |
| `claimed_coverage` | Compiled bundle, receipt, one imported decision | Dhrithi |
| `observed_domain_verdict` | Sanitized trace under the full-recovery oracle, next to the loose recovery-attempt check | Dhrithi |

The example's own README lists every scenario. The example checks two separations by comparing
column digests:

- When only the shared headroom changes from unbounded to 6, the forecast moves from 15/15 to 6/24
  and the observed verdicts do not change.
- When only the trace's mirror revision changes from r7 to r6, the domain verdict moves from pass
  to fail and the forecast does not change.

A mirror configured on r6 closes the route mask, and the contract-compliant recovery through it is
0, even though the endpoint alone has 15 reads/min of room. A recovered trace marked incomplete
keeps its forecast and reports the delivered outcome as `inconclusive`.

`samya` is an optional dependency of the example only. Dhrithi never imports it. Without it, the
example prints a note and marks the forecast column `"available": false`. The tests in
`tests/test_example_guide_agent.py` run the example in both modes. The forecast-number tests are
skipped when `samya` is absent.
