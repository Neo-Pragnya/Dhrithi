# SLO evaluation (DHR-SLO)

> **In plain words.** Pin what a good response is, give the counts for a window and the objective, and Dhrithi gives
> the exact burn rate: how fast the error budget is being used. Two windows and a policy give an alert condition. See
> [Observation windows and SLO](../concepts/observation-windows-and-slo.md) and
> [Evidence lesson 6](../evidence/06-is-the-service-keeping-its-promise.md).

Each of the three questions below has its own result type, marked by a `result_type` field:

| Question | `result_type` | Function | Request → result schema |
| --- | --- | --- | --- |
| How fast is a production window consuming the error budget? | `production_window_coverage` | `evaluate_slo_window`, `evaluate_alert`, `evaluate_slo_series` | `dhrithi.slo-window/1` → `dhrithi.slo-window-result/1`; `dhrithi.slo-alert/1` → `dhrithi.slo-alert-result/1`; `dhrithi.slo-series/1` → `dhrithi.slo-series-result/1` |
| Did an offline fault experiment stop where it should, and how much did it expose? | `experiment_stop_condition` | `evaluate_experiment` | `dhrithi.slo-experiment/1` → `dhrithi.slo-experiment-result/1` |
| How did a set of CI fixtures fare? | `offline_fixture_quality` | `evaluate_fixture_quality` | `dhrithi.slo-fixtures/1` → `dhrithi.slo-fixture-quality/1` |

The CLI form is `dhrithi slo FILE`, which picks the operation from `schema`. The exit codes are:

- 0: evaluated, clear or completed.
- 1: `definition_mismatch`, `firing` or `aborted`.
- 3: `insufficient_traffic`.

## The definition is pinned

```json
"definition": {"sli_id": "guide-good", "version": 2,
               "eligibility": "authorized query in the supported corpus",
               "good_event": "timely complete response with a current section reference"}
```

Each window names the definition its counts were taken under (`sli_id`, `sli_version`). Counts
taken under another id or version get the status `definition_mismatch` and no burn rate. Changing
what counts as good, for example counting partial answers, creates a new version, so a new
baseline cannot be mistaken for an improvement. The result also carries the definition's SHA-256.

## Burn rate

The objective is an exact decimal string strictly between 0 and 1, such as `"0.999"`. The rate is:

```
burn_rate = (bad / eligible) / (1 - objective)
```

It is computed exactly. 6 bad out of 1,000 eligible requests at `0.999` gives
`{"reduced": "6", "decimal": "6"}`, with `bad=6` and `eligible=1000` kept in `window.counts`. With
zero eligible requests, the status is `insufficient_traffic` and `burn_rate` is `null`, never 0.
A `bad` count above `eligible` is a validation error (`out_of_range`).

## Multi-window alert

```json
"policy": {"policy_id": "page-fast", "version": 3, "require": "both",
           "short_threshold": "14.4", "long_threshold": "14.4"}
```

A window breaches when `threshold <= burn_rate`, so the threshold itself counts as a breach.

- **`require: "both"`.** The alert is `firing` only when both windows breach. It is `clear` when
  either window demonstrably does not breach.
- **`require: "either"`.** The alert is `firing` when either window breaches.

A window with no defined burn rate has `breach: null`. The condition is `insufficient_traffic` when
the decision depends on such a window. A recovering incident is a short window that clears while
the long window still breaches. It is `clear` under `both` and `firing` under `either`. In both
cases the raw window counts are identical.

Worked values from [`examples/evidence/slo_burn.py`](../../examples/evidence/slo_burn.py), objective `"0.999"`,
policy `page-fast` v3 with both thresholds `"14.4"`:

| Short window | Long window | `require` | `condition` |
| --- | --- | --- | --- |
| 9/500, burn 18 | 90/6000, burn 15 | `both` | `firing` |
| 1/500, burn 2 | 90/6000, burn 15 | `both` | `clear` |
| 1/500, burn 2 | 90/6000, burn 15 | `either` | `firing` |
| 9/500, burn 18 | 144/10000, burn 14.4 | `both` | `firing` (the threshold itself breaches) |
| 0/0, burn `null` | 90/6000, burn 15 | `both` | `insufficient_traffic` |

## Offline fault experiment

```json
{"schema": "dhrithi.slo-experiment/1", "experiment_id": "exp-1", "environment": "offline_fixture",
 "revision": "rel-7", "clock": "synthetic", "stop": {"max_misses": 2},
 "cohorts": [{"cohort_id": "treatment", "requests": ["t1", "t2", "t3"]},
             {"cohort_id": "control",   "requests": ["c1", "c2", "c3"]}],
 "observations": [{"request_id": "t1", "outcome": "miss"}, {"request_id": "c1", "outcome": "good"},
                  {"request_id": "t2", "outcome": "miss"}]}
```

Observations are listed in execution order. When the misses reach `max_misses`, the experiment is
`aborted` and the result reports:

- `abort`: the reason `max_misses_reached` and the request at which the experiment stopped.
- `exposed`: the number of requests that actually ran, against `planned`. The truncated
  denominator is disclosed with `truncated: true`.
- For each cohort: planned, exposed, good, miss, the exposed request IDs and the requests never exposed.

Observations after the stop are counted in `observations_after_stop` and excluded from every other
count. Without a stop, the status is `completed` when every planned request was observed, and
`incomplete` otherwise. Only `environment: "offline_fixture"` and `clock: "synthetic"` are accepted
in this version. Dhrithi does not run or stop a live canary.

## Fixture quality

The fixture result aggregates per-case verdicts with the hard-gate precedence fail > unknown >
pass. It carries `measures: "release_property"` and `production_slo: "not_measured"`: passing CI
fixtures say nothing about a production SLO.
