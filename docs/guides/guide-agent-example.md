# The guide-agent reference example

`examples/guide-agent/` in the repository is not shipped in the wheel. It is a **synthetic
executed fixture**, built from four frozen guide traces, the v1 contract, receipt and decision
fixtures, and an optional capacity projection.

```sh
python examples/guide-agent/guide_example.py                 # forecast column when samya is installed
python examples/guide-agent/guide_example.py --without-samya # forecast column marked unavailable
```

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
