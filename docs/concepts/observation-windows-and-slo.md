---
title: "Observation windows and SLO"
description: "How counters become time-bounded evidence: deltas and resets, freshness judged against a supplied time, what measured means, exact burn rates, thresholds and two-window alerts."
---

# Observation windows and SLO

This page explains the design of Dhrithi's signal evaluation. The hands-on versions are
[Evidence lesson 5](../evidence/05-watching-a-number.md) and [lesson 6](../evidence/06-is-the-service-keeping-its-promise.md);
the exact rules are in the [observation windows](../reference/observation-windows.md) and [SLO](../reference/slo.md)
references.

## Three principles

1. **No clock.** Dhrithi never reads the time. Every age is `as_of − observed_at`, where `as_of` is part of the
   request. The same request always gives the same bytes, today or in a year, which is what makes a result evidence.
2. **No floats.** Every count is an integer and every ratio a fraction of integers, written with its reduced form
   and, when it terminates, its exact decimal. A burn rate equal to a threshold is equal, not "almost".
3. **Unknown is not zero.** A window that cannot give a number says why, with its own status. It never gives 0.

## Counters and deltas

A counter only goes up. A window `[start, end)` is measured by reading each counter at both ends; the **delta** is
the difference. Two counters are used, requests and errors, and the error fraction is
`errors_delta / requests_delta`.

## Resets

A process restart sets its counters back to 0, so the end reading can be smaller than the start. Dhrithi does not
guess. If the request declares `{"value_before_reset": n}`, the delta is `(n − start) + end`: what was counted
before the restart plus what was counted after. If the counter went down and no reset was declared, the window is
`incomplete` (`counter_reset_without_details`). If the declared details do not fit the readings, it is
`reset_detail_inconsistent`. A reset that ends above its start value cannot be told from ordinary growth; nothing can
detect it from two readings.

## Freshness

The **end** reading is judged against a **freshness profile**: an ID, a version and `max_age_s`. A reading is fresh
when `0 ≤ age ≤ max_age_s`; the limit includes itself, so 30 seconds is fresh under a 30-second profile and 31 is
stale. The start reading is not judged, because the start of a five-minute window is five minutes old by
construction. A reading observed after `as_of` has an unknown age and makes the window `unknown`
(`observed_after_as_of`). The profile's ID and version are copied into the result, so a reader knows which rule
judged it.

## What `measured` means

The status is the first of these that applies:

| Status | Cause | The consumer gets |
| --- | --- | --- |
| `unknown` | A reading is missing or from after `as_of`. | no value |
| `incomplete` | A counter went down without details, the details do not fit, or errors grew more than requests. | no value |
| `stale` | The end reading is too old. | no value; `last_value` and `age_s` |
| `zero_traffic` | No request in the window. | no value; `denominator: 0` |
| `measured` | None of the above. | `value` |

`measured` is therefore a promise: every reading present and in the past, both deltas consistent, the end reading
fresh, and traffic to divide by. The result has a `consumer` part for anything that charts or alerts: only a
`measured` consumer carries a value, and the other four states stay distinct from each other and from a measured 0.

## From windows to an SLO

An SLO adds a definition and an objective.

- The **SLI definition** says which requests count and which are good, with an ID and a **version**. Counts taken
  under another ID or version are `definition_mismatch`, with no burn rate: a new meaning of "good" is a new
  baseline, never an improvement. The result carries the definition's SHA-256.
- The **objective** is an exact decimal string strictly between 0 and 1, such as `"0.999"`. The **error budget** is
  `1 − objective`.

The **burn rate** is how fast the budget is being used:

```
burn_rate = (bad / eligible) / (1 - objective)
```

A burn rate of 1 uses the budget exactly as fast as the objective allows. With 0 eligible requests there is no rate
(`insufficient_traffic`), never 0.

## Thresholds and two-window alerts

A window **breaches** when `threshold <= burn_rate`: the threshold itself breaches. An alert policy combines a short
window, which reacts fast, and a long one, which is steady:

| `require` | `firing` when | `clear` when |
| --- | --- | --- |
| `both` | both windows breach | either window demonstrably does not |
| `either` | either window breaches | neither does |

A window with no defined rate has `breach: null`, and if the condition depends on it the alert is
`insufficient_traffic`. The policy has an ID and a version and is part of the input, because the same counts can be
`clear` under one policy and `firing` under another: a short window that recovered while the long one still breaches
is exactly that case.

## What this does not do

Dhrithi does not collect telemetry, sample traces or run a collector, and it does not page anyone. It evaluates the
readings and counts it is given. It cannot tell that two counters measure the same population; it only flags errors
growing faster than requests.

## Read next

- [Evidence lesson 5](../evidence/05-watching-a-number.md) and [lesson 6](../evidence/06-is-the-service-keeping-its-promise.md)
- [Observation windows reference](../reference/observation-windows.md) and [SLO reference](../reference/slo.md)
