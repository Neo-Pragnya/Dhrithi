# Observation windows (DHR-OBS)

> **In plain words.** Give Dhrithi two readings of a request counter and an error counter, and the time you are
> judging at; it gives the error fraction for the window, or says exactly why it cannot: missing, inconsistent,
> stale or no traffic. See [Observation windows and SLO](../concepts/observation-windows-and-slo.md) and
> [Evidence lesson 5](../evidence/05-watching-a-number.md).

Dhrithi turns captured counters and events into time-bounded evidence. It reports unknown values
explicitly and states the age of every measurement. It never reads a clock. Every age is
`as_of - observed_at`, where `as_of` is supplied in the request. The same request therefore always
gives the same bytes. All arithmetic is exact: integers, and ratios of integers. No result contains a float.

| Function | Request schema | Result schema | CLI |
| --- | --- | --- | --- |
| `project_window(request)` | `dhrithi.obs-window/1` | `dhrithi.obs-projection/1` | `dhrithi obs FILE` |
| `normalize_events(request)` | `dhrithi.obs-events/1` | `dhrithi.obs-event-normalization/1` | `dhrithi obs FILE` |
| `project_series(request)` | `dhrithi.obs-series/1` | `dhrithi.obs-series-projection/1` | `dhrithi obs FILE` |

A request can be a mapping, JSON text (`str`), or the raw JSON `bytes` as received. A malformed
request raises a `DhrithiError` subclass with a reason code: `unknown_field`,
`missing_field`, `invalid_type`, `invalid_time`, `invalid_value`, `out_of_range`,
`duplicate_rule_id`, or `unsupported_major` for a schema major other than 1. A valid request with
a bad outcome is reported as a status, never as an exception.

## One window

```json
{"schema": "dhrithi.obs-window/1", "window_id": "w1", "signal": "guide-search",
 "start": "2026-01-01T00:00:00Z", "end": "2026-01-01T00:05:00Z", "as_of": "2026-01-01T00:05:30Z",
 "freshness": {"profile_id": "replay-small", "version": 1, "max_age_s": 30},
 "requests": {"start": {"value": 1000, "observed_at": "2026-01-01T00:00:00Z"},
              "end":   {"value": 1100, "observed_at": "2026-01-01T00:05:00Z"},
              "reset": null},
 "errors":   {"start": {"value": 50, "observed_at": "2026-01-01T00:00:00Z"},
              "end":   {"value": 52, "observed_at": "2026-01-01T00:05:00Z"}}}
```

- **Window.** The window is half-open: `[start, end)`. The end must be after the start.
- **Readings.** A reading is `{value, observed_at}`, or `null` when it is missing.
- **Resets.** `reset` is optional. `{"value_before_reset": n}` declares that the counter restarted
  from zero after reaching `n`. The delta is then `(n - start) + end`.
- **Freshness.** Freshness is judged on the end reading only, because the start reading of a
  window is old by construction. A reading is `fresh` when `0 <= age <= max_age_s`, so the limit
  is inclusive: 30 s is fresh and 31 s is stale under a 30 s profile. A reading observed after
  `as_of` has an `unknown` age. The profile id and version are copied into the result.

The result's `status` is the first entry in this table that applies:

| `status` | When | `error_fraction` | `consumer.state` |
| --- | --- | --- | --- |
| `unknown` | A reading is missing, or observed after `as_of` | `null` | `unknown` |
| `incomplete` | A counter went down with no reset details, or errors grew faster than requests | `null` | `incomplete` |
| `stale` | The end reading is older than the profile allows | computed | `stale`, with `last_value` and `age_s` kept |
| `zero_traffic` | The request delta is 0 | `null` (undefined, never 0) | `zero_traffic`, with `denominator: 0` |
| `measured` | Fresh and complete, with traffic | `2/100` | `measured`, with `value` |

`consumer` is the projection a numerical consumer may use. Only a `measured` state carries a value.
The other four states stay distinct from each other and from a measured zero.

An exact ratio is written as
`{"numerator": 2, "denominator": 100, "reduced": "1/50", "decimal": "0.02"}`:

- `numerator` and `denominator` are kept as measured. A counter delta, numerator or denominator beyond
  2^53 − 1 is written as `null`, because the profile has no larger integers (see
  [schemas](schemas.md), "Out-of-range values").
- `reduced` is the fraction in lowest terms.
- `decimal` is the exact terminating decimal, or `null` when the decimal does not terminate.

`request_rate_per_s` is the request delta divided by the window length in seconds.

Worked values from [`examples/evidence/observation_window.py`](../../examples/evidence/observation_window.py), all
over a 300-second window with a 30-second profile:

| Input | `status` | Deltas (requests, errors) | `error_fraction` | Issues |
| --- | --- | --- | --- | --- |
| 1000 → 1100, 50 → 52, end read 10 s before `as_of` | `measured` | 100, 2 | 2/100, reduced 1/50, decimal 0.02 | none |
| 1000 → (1080, reset) → 40, 50 → (51, reset) → 3 | `measured` | 120, 4 | 4/120, reduced 1/30, decimal `null` | none; rate 2/5 per s |
| the first, judged 31 s after the end reading | `stale` | 100, 2 | 2/100 | `stale_reading` ×2; consumer keeps `last_value`, `age_s` 31 |
| the first, judged exactly 30 s after | `measured` | 100, 2 | 2/100 | none |
| no change in either counter | `zero_traffic` | 0, 0 | `null` | none |
| the request end reading `null` | `unknown` | `null`, 2 | `null` | `missing_reading` |
| requests 1000 → 40 with no reset | `incomplete` | `null`, 2 | `null` | `counter_reset_without_details` |

Result-level issue codes:

- `missing_reading`
- `observed_after_as_of`
- `stale_reading`
- `counter_reset_without_details`
- `reset_detail_inconsistent`
- `errors_exceed_requests`

## Events: capture time and receive time

```json
{"schema": "dhrithi.obs-events/1", "source": "guide-adapter",
 "deployments": [{"deployment_id": "rel-1", "active_from": "2026-01-01T00:00:00Z"},
                 {"deployment_id": "rel-2", "active_from": "2026-01-01T00:10:00Z"}],
 "window": {"start": "2026-01-01T00:05:00Z", "end": "2026-01-01T00:10:00Z"},
 "events": [{"event_id": "e1", "captured_at": "2026-01-01T00:09:58Z", "received_at": "2026-01-01T00:10:04Z"},
            {"event_id": "e2", "received_at": "2026-01-01T00:10:05Z"}]}
```

`received_at` must be a valid wire time, because it is the receiver's own stamp. `captured_at`
can be anything, and is classified rather than rejected:

| `captured_at` | `event_time` | `ordering` | Quality code |
| --- | --- | --- | --- |
| A valid UTC instant no later than `received_at` | the same instant | `usable` | none |
| Absent or `null` | `null` | `unusable` | `missing_event_time` |
| Not a valid wire time (`2026-02-30…`, an offset, another type) | `null` | `unusable` | `invalid_event_time` (the original string is kept in `captured_at`) |
| Later than `received_at` | `null` | `unusable` | `captured_after_received` |

The receive time is never copied into `event_time`.

A usable event is attached to the deployment active at its capture time, meaning the latest
`active_from <= event_time`. An event captured before a rollout but received after it therefore
belongs to the earlier deployment. `attribution` is one of three values:

- `capture_time`
- `before_first_deployment`
- `unusable_event_time`

`counts` keeps the received total as the denominator: `received = usable_for_ordering + unusable_for_ordering`.

## Series: the batch path

`dhrithi.obs-series/1` takes `samples: [["YYYY-MM-DDTHH:MM:SSZ", requests, errors], ...]` with
strictly increasing times, and projects one window per consecutive pair in a single call. The
result is compact:

- `status` is one letter per window: `m` measured, `z` zero traffic, `i` incomplete.
- `requests` and `errors` are arrays of deltas. The deltas of an incomplete window are `null`.
- `latest` gives the age and freshness of the last sample.

Pass the raw `bytes` for the fastest path. The measured speeds are in
[`benchmarks/signals-RESULTS.md`](../../benchmarks/signals-RESULTS.md).

## What this does not do

Dhrithi does not collect telemetry, sample traces or run a collector. It evaluates the readings it
is given. It cannot tell that two counters measure the same population; it only flags errors
growing faster than requests. A reset that ends above the start value looks like ordinary growth.
