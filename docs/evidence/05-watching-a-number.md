---
title: "Evidence 5. Watching a number over time"
description: "Turn two readings of a request counter and an error counter into a five-minute error fraction, and see what happens when a counter resets, a reading is old, a reading is missing, or nothing happened."
---

# Evidence 5. Watching a number over time

Your service counts requests and errors with two **counters**: numbers that only go up. To know the error rate over
the last five minutes, you read both counters at the start and at the end of the window and subtract. That is easy
when everything goes well. This page is about what happens when it does not: the service restarts and its counters
start again from zero, the last reading is old, a reading is missing, or no request arrived at all.

Dhrithi's rule is simple: **only a clean, fresh window with traffic gives a number**. Every other case gets its own
name, so "we do not know" never looks like "0 errors". Time: about 15 minutes.

## The words on this page

| Word | Meaning |
| --- | --- |
| **window** | A time span `[start, end)`: the start is inside, the end is not. |
| **reading** | A counter's value and when it was read: `{value, observed_at}`. |
| **delta** | How much a counter grew in the window: end minus start. |
| **reset** | The counter restarted from 0, for example because the process restarted. |
| **`as_of`** | The time you are judging the window at. Dhrithi never reads a clock: you supply it, so the same input always gives the same answer. |
| **freshness profile** | How old the end reading may be, in seconds (`max_age_s`), with an ID and version. |

## The input

[`examples/evidence/data/window-measured.json`](../../examples/evidence/data/window-measured.json) is one
`dhrithi.obs-window/1` request. Synthetic values: a five-minute window, requests 1000 → 1100, errors 50 → 52, end
readings taken 10 seconds before `as_of`, and a profile `replay-small` that allows 30 seconds.

| Field | Meaning |
| --- | --- |
| `window_id`, `signal` | Your names for the window and for what is measured. |
| `start`, `end` | The window. |
| `as_of` | The time of judgement. |
| `freshness` | `profile_id`, `version`, `max_age_s`. Copied into the result, so you can tell which rule was applied. |
| `requests`, `errors` | Each has a `start` and an `end` reading (either may be `null` when missing) and an optional `reset`. |

## Run it

[`examples/evidence/observation_window.py`](../../examples/evidence/observation_window.py) projects that window, a
window with a reset, and then four copies that each change one thing:

<!-- example: evidence/observation_window.py -->
```python
"""Observation windows: one counter window projected six ways (measured, reset, stale, zero traffic, unknown,
incomplete).

Starts from data/window-measured.json (a synthetic five-minute window of a request counter and an error counter)
and changes one thing at a time, so each status can be seen next to the input that caused it.
"""

import copy
import json
from pathlib import Path

import dhrithi

measured = json.loads(Path("data/window-measured.json").read_text(encoding="utf-8"))
reset = json.loads(Path("data/window-reset.json").read_text(encoding="utf-8"))


def show(label: str, window: dict) -> None:
    p = dhrithi.project_window(window)
    frac = (
        "null"
        if p.error_fraction is None
        else (
            f"{p.error_fraction.numerator}/{p.error_fraction.denominator}"
            f" (reduced {p.error_fraction.reduced}, decimal {p.error_fraction.decimal})"
        )
    )
    print(f"{label}")
    print(
        f"  status {p.status} | requests_delta {p.requests_delta} | errors_delta {p.errors_delta}"
    )
    print(f"  error_fraction {frac}")
    print(f"  consumer_state {p.consumer_state} | issues {list(p.issues)}")


show("measured: 1000 -> 1100 requests, 50 -> 52 errors, read 10 s before as_of", measured)

show("reset: requests 1000 -> 1080, restart, -> 40; errors 50 -> 51, restart, -> 3", reset)
p = dhrithi.project_window(reset)
print(
    "  request_rate_per_s",
    p.request_rate_per_s.reduced,
    "| requests reset:",
    p.to_json()["counters"]["requests"]["reset"],
)

stale = copy.deepcopy(measured)
stale["as_of"] = "2026-01-01T00:05:31Z"
show("stale: the same readings, judged 31 s after the end reading (profile allows 30)", stale)
print(
    "  consumer:", json.dumps(dhrithi.project_window(stale).to_json()["consumer"], sort_keys=True)
)

edge = copy.deepcopy(measured)
edge["as_of"] = "2026-01-01T00:05:30Z"
print("exactly 30 s old:", dhrithi.project_window(edge).status)

zero = copy.deepcopy(measured)
zero["requests"]["end"]["value"] = 1000
zero["errors"]["end"]["value"] = 50
show("zero traffic: no request arrived in the window", zero)

unknown = copy.deepcopy(measured)
unknown["requests"]["end"] = None
show("unknown: the end reading of the request counter is missing", unknown)

dropped = copy.deepcopy(measured)
dropped["requests"]["end"]["value"] = 40
show("incomplete: the request counter went down, and no reset was declared", dropped)
```

<!-- expected: evidence/observation_window.py -->
```text
measured: 1000 -> 1100 requests, 50 -> 52 errors, read 10 s before as_of
  status measured | requests_delta 100 | errors_delta 2
  error_fraction 2/100 (reduced 1/50, decimal 0.02)
  consumer_state measured | issues []
reset: requests 1000 -> 1080, restart, -> 40; errors 50 -> 51, restart, -> 3
  status measured | requests_delta 120 | errors_delta 4
  error_fraction 4/120 (reduced 1/30, decimal None)
  consumer_state measured | issues []
  request_rate_per_s 2/5 | requests reset: detailed
stale: the same readings, judged 31 s after the end reading (profile allows 30)
  status stale | requests_delta 100 | errors_delta 2
  error_fraction 2/100 (reduced 1/50, decimal 0.02)
  consumer_state stale | issues ['stale_reading', 'stale_reading']
  consumer: {"age_s": 31, "last_value": {"decimal": "0.02", "denominator": 100, "numerator": 2, "reduced": "1/50"}, "state": "stale", "value": null}
exactly 30 s old: measured
zero traffic: no request arrived in the window
  status zero_traffic | requests_delta 0 | errors_delta 0
  error_fraction null
  consumer_state zero_traffic | issues []
unknown: the end reading of the request counter is missing
  status unknown | requests_delta None | errors_delta 2
  error_fraction null
  consumer_state unknown | issues ['missing_reading']
incomplete: the request counter went down, and no reset was declared
  status incomplete | requests_delta None | errors_delta 2
  error_fraction null
  consumer_state incomplete | issues ['counter_reset_without_details']
```

## Each case

**Measured.** Requests grew by 100, errors by 2. The error fraction is `2/100`. It is written four ways:
`numerator` 2 and `denominator` 100 as measured, `reduced` `1/50` in lowest terms, and `decimal` `0.02`. No result
ever contains a floating-point number; every ratio is exact.

**A counter reset.** This one has its own picture:

![A request counter reads 1000 at the start of the window, climbs to 1080, the process restarts and the counter starts again from 0, and it reads 40 at the end. The delta is (1080 - 1000) + 40 = 120. The error counter does the same: (51 - 50) + 3 = 4. The error fraction is 4/120, reduced 1/30](../assets/figures/ev-counter-reset.svg)

Subtracting naively gives 40 − 1000 = −960, which is nonsense. The request's `reset` block,
`{"value_before_reset": 1080}`, says the counter reached 1080 before it restarted. The delta is then
`(1080 − 1000) + 40 = 120`, and the same for errors gives `(51 − 50) + 3 = 4`. The fraction is `4/120`, reduced
`1/30`. Its `decimal` is `None` because 1/30 = 0.0333… never ends, and Dhrithi will not round. The request rate is
120 requests over 300 seconds: `2/5` per second. The result marks the counter's reset as `detailed`.

**Stale.** The same readings, judged 31 seconds after the end reading. The profile allows 30, so the status is
`stale`, with one `stale_reading` issue per counter. The fraction is still computed, but the **consumer** view
(the part a dashboard or alert should read) carries `value: null`, keeps the last value in `last_value`, and states
its age, `age_s: 31`. Exactly 30 seconds is still `measured`: the limit includes its own value.

**Zero traffic.** No request in the window. The error fraction would be 0/0, which is not a number, so it is
`null` and the status is `zero_traffic`. It is never reported as 0% errors.

**Unknown.** The end reading of the request counter is missing (`null`). There is nothing to subtract, so the
request delta is `None`, the status is `unknown`, and the issue is `missing_reading`. The error delta is still
reported, because its readings are there.

**Incomplete.** The request counter went *down* (1000 → 40) and no reset was declared. Dhrithi does not guess
whether the counter restarted: the delta is `None`, the status is `incomplete`, and the issue is
`counter_reset_without_details`.

## How the status is chosen

The first row that applies wins:

| `status` | When | `error_fraction` | What the consumer gets |
| --- | --- | --- | --- |
| `unknown` | A reading is missing, or observed after `as_of` | `null` | state `unknown`, no value |
| `incomplete` | A counter went down without reset details, the reset details do not fit, or errors grew more than requests | `null` | state `incomplete`, no value |
| `stale` | The end reading is older than `max_age_s` | computed | state `stale`, `last_value` and `age_s` |
| `zero_traffic` | The request delta is 0 | `null` | state `zero_traffic`, `denominator: 0` |
| `measured` | Fresh, complete, with traffic | computed | state `measured`, `value` |

The issue codes are `missing_reading`, `observed_after_as_of`, `stale_reading`,
`counter_reset_without_details`, `reset_detail_inconsistent` and `errors_exceed_requests`. Freshness is judged on
the end reading only: the start reading of a five-minute window is five minutes old by design.

## What "measured" means

`measured` is a promise with three parts: every reading is present and not from the future, both deltas make sense,
and the end reading is no older than the profile allows. Only then does `consumer.value` hold a number. Anything
that reads Dhrithi's output into a chart or an alert should read `consumer`, not `error_fraction`, and treat the four
other states as "no value", each for its own reason.

## On the command line

<!-- console: evidence -->
```console
$ dhrithi obs data/window-reset.json | grep -E '"(status|reduced|decimal)"'
      "decimal": null,
      "reduced": "1/30"
    "decimal": null,
    "reduced": "1/30"
    "decimal": "0.4",
    "reduced": "2/5"
  "status": "measured",
```

## Common mistakes

- **Treating `null` as 0.** A `zero_traffic` or `unknown` window has no error fraction. Charting it as 0% hides an
  outage of the measurement itself.
- **Leaving out the reset.** If the process restarted, say so with `value_before_reset`. Without it the window is
  `incomplete`, which is correct but useless.
- **Using the wall clock for `as_of`, then expecting the same answer tomorrow.** Store the `as_of` you used with
  the result.

## What you learned

- A window gives a number only when it is fresh, complete and has traffic: that is `measured`.
- A declared reset is added back correctly; an undeclared drop is `incomplete`.
- Ratios are exact; a non-terminating decimal is `null`, never rounded.

**Next:** [6. Is the service keeping its promise?](06-is-the-service-keeping-its-promise.md). The design is in
[Observation windows and SLO](../concepts/observation-windows-and-slo.md) and the exact rules in the
[reference](../reference/observation-windows.md).
