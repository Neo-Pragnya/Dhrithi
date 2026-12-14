---
title: "Evidence 6. Is the service keeping its promise?"
description: "Write down what a good response is, count bad ones in a window, turn that into a burn rate against an objective, and decide an alert from a short and a long window, including the case where the rate equals the threshold."
---

# Evidence 6. Is the service keeping its promise?

A promise such as "99.9% of answers are good" is a **service level objective** (SLO). To check it you need three
things: an exact definition of a good answer, counts of good and bad answers over a period, and a way to say how
fast the bad ones are using up what the promise allows. This page does all three with exact arithmetic, then decides
an alert from two windows at once. Time: about 15 minutes. [Lesson 5](05-watching-a-number.md) explains windows.

## The words on this page

| Word | Meaning |
| --- | --- |
| **SLI** (service level indicator) | The definition of what is measured: which requests count (`eligibility`) and which of them are good (`good_event`). It has an ID and a version. |
| **objective** | The share that must be good, as an exact decimal string such as `"0.999"`. |
| **error budget** | What the objective allows to go wrong: 1 − 0.999 = 1/1000 of eligible requests. |
| **burn rate** | How fast the budget is being used. 1 means exactly as fast as allowed; 6 means six times too fast. |
| **threshold** | The burn rate at or above which a window counts as breaching. |

## The formula

```
burn_rate = (bad / eligible) / (1 - objective)
```

Six bad answers out of 1,000 eligible is a bad fraction of 6/1000 = 3/500. The objective allows 1/1000. So the burn
rate is (3/500) / (1/1000) = 6: the budget is going six times faster than the promise allows. Every step is an exact
fraction; nothing is rounded.

## In one picture

![The SLI guide-good version 2 with objective 0.999. One hour window: 6 bad out of 1000 eligible, burn rate 6. A two-window alert with threshold 14.4: short window 9 of 500, burn 18, breach; long window 90 of 6000, burn 15, breach; firing. When the short window recovers to 1 of 500, burn 2, the alert is clear under require both and firing under require either](../assets/figures/ev-slo-burn.svg)

## Run it

[`examples/evidence/slo_burn.py`](../../examples/evidence/slo_burn.py) reads
[`data/slo-window.json`](../../examples/evidence/data/slo-window.json) and
[`data/slo-alert.json`](../../examples/evidence/data/slo-alert.json). Synthetic counts.

<!-- example: evidence/slo_burn.py -->
```python
"""SLO burn rate: one window, then a two-window alert, including the case where the burn rate equals the threshold.

Reads data/slo-window.json and data/slo-alert.json (synthetic counts for the SLI "guide-good", version 2, with the
objective 0.999). Every rate is an exact fraction; nothing is rounded.
"""

import copy
import json
from pathlib import Path

import dhrithi

window = json.loads(Path("data/slo-window.json").read_text(encoding="utf-8"))
alert = json.loads(Path("data/slo-alert.json").read_text(encoding="utf-8"))

r = dhrithi.evaluate_slo_window(window)
print("window", r.window_id, "| status", r.status, "| eligible", r.eligible, "| bad", r.bad)
print("  bad_fraction:", r.to_json()["bad_fraction"]["reduced"], "| allowed: 1 - 0.999 = 1/1000")
print("  burn_rate:", r.burn_rate.reduced, "(decimal", r.burn_rate.decimal + ")")
print(
    "  counted_under:",
    r.to_json()["counted_under"],
    "| definition_sha256 starts",
    r.definition_sha256[:12],
)

none = copy.deepcopy(window)
none["window"]["eligible"] = 0
none["window"]["bad"] = 0
print(
    "no eligible traffic:",
    dhrithi.evaluate_slo_window(none).status,
    "| burn_rate",
    dhrithi.evaluate_slo_window(none).burn_rate,
)

old = copy.deepcopy(window)
old["window"]["sli_version"] = 1
print("counted under version 1:", dhrithi.evaluate_slo_window(old).status)
print()


def show(label: str, request: dict) -> None:
    a = dhrithi.evaluate_alert(request)
    s = "null" if a.short.burn_rate is None else a.short.burn_rate.decimal
    lg = "null" if a.long.burn_rate is None else a.long.burn_rate.decimal
    print(f"{label}: {a.condition}")
    print(
        f"  short {a.short.window_id} {a.short.bad}/{a.short.eligible} burn {s} breach {a.short_breach}"
        f" | long {a.long.window_id} {a.long.bad}/{a.long.eligible} burn {lg} breach {a.long_breach}"
    )


print(
    "policy:",
    alert["policy"]["policy_id"],
    "v" + str(alert["policy"]["version"]),
    "| require",
    alert["policy"]["require"],
    "| thresholds",
    alert["policy"]["short_threshold"],
)
show("both windows burning fast", alert)

recovering = copy.deepcopy(alert)
recovering["short"]["bad"] = 1
show("short window recovered (require both)", recovering)
either = copy.deepcopy(recovering)
either["policy"]["require"] = "either"
show("the same counts under require either", either)

edge = copy.deepcopy(alert)
edge["long"]["eligible"] = 10000
edge["long"]["bad"] = 144
show("long burn exactly at the threshold", edge)

quiet = copy.deepcopy(alert)
quiet["short"]["eligible"] = 0
quiet["short"]["bad"] = 0
show("no traffic in the short window", quiet)
```

<!-- expected: evidence/slo_burn.py -->
```text
window hour-00 | status evaluated | eligible 1000 | bad 6
  bad_fraction: 3/500 | allowed: 1 - 0.999 = 1/1000
  burn_rate: 6 (decimal 6)
  counted_under: guide-good@2 | definition_sha256 starts b6ca2b61f846
no eligible traffic: insufficient_traffic | burn_rate None
counted under version 1: definition_mismatch

policy: page-fast v3 | require both | thresholds 14.4
both windows burning fast: firing
  short short-5m 9/500 burn 18 breach True | long long-1h 90/6000 burn 15 breach True
short window recovered (require both): clear
  short short-5m 1/500 burn 2 breach False | long long-1h 90/6000 burn 15 breach True
the same counts under require either: firing
  short short-5m 1/500 burn 2 breach False | long long-1h 90/6000 burn 15 breach True
long burn exactly at the threshold: firing
  short short-5m 9/500 burn 18 breach True | long long-1h 144/10000 burn 14.4 breach True
no traffic in the short window: insufficient_traffic
  short short-5m 0/0 burn null breach None | long long-1h 90/6000 burn 15 breach True
```

## One window

The request has three parts:

| Part | Holds |
| --- | --- |
| `definition` | The SLI: `sli_id` `guide-good`, `version` 2, and in words its `eligibility` and `good_event`. |
| `objective` | `"0.999"`, strictly between 0 and 1. |
| `window` | `window_id`, `start`, `end`, the `revision` that served the traffic, the `sli_id` and `sli_version` the counts were taken under, `eligible` and `bad`. |

The first four lines of output read:

- **`status evaluated`**, with `eligible 1000` and `bad 6` kept as given.
- **`bad_fraction 3/500`** and the budget `1/1000`, giving **`burn_rate 6`**.
- **`counted_under guide-good@2`**, and the definition's SHA-256. If someone later changes what "good" means, the
  digest changes too, so old and new results cannot be confused.

Then two refusals:

- **No eligible traffic: `insufficient_traffic`, `burn_rate None`.** 0 bad out of 0 is not "perfect"; it is no
  evidence. The burn rate is `null`, never 0.
- **Counted under version 1: `definition_mismatch`.** The counts were taken under an older definition. Comparing
  them with version 2 would mix two different measurements, so there is no burn rate.

## Two windows, one alert

A short window (5 minutes) reacts quickly but is noisy. A long window (1 hour) is steady but slow. A common alert
policy pages only when **both** are burning fast. The policy is pinned like the SLI: `policy_id` `page-fast`,
`version` 3, `require` `both`, and a threshold for each window, here 14.4 for both.

| Case | Short window | Long window | `require` | Condition |
| --- | --- | --- | --- | --- |
| Both burning | 9/500, burn 18, breach | 90/6000, burn 15, breach | `both` | `firing` |
| Short recovered | 1/500, burn 2, no breach | 90/6000, burn 15, breach | `both` | `clear` |
| The same counts | 1/500, burn 2, no breach | 90/6000, burn 15, breach | `either` | `firing` |
| Long exactly at threshold | 9/500, burn 18, breach | 144/10000, burn 14.4, breach | `both` | `firing` |
| No short traffic | 0/0, burn `null`, breach `None` | 90/6000, burn 15, breach | `both` | `insufficient_traffic` |

Three things to notice:

- **The threshold itself breaches.** A window breaches when `threshold <= burn_rate`. With exact fractions, 144/10000
  divided by 1/1000 is exactly 14.4, so the comparison is exact too. With floating-point numbers, this case could go
  either way.
- **A recovering incident.** When the short window has calmed down but the long one still shows the damage, `both`
  says `clear` and `either` says `firing`. The counts are identical; only the policy differs, which is why the
  policy is part of the input and the result.
- **No traffic is not "clear".** When the decision depends on a window with no burn rate, the condition is
  `insufficient_traffic`.

## On the command line

`dhrithi slo FILE` picks the operation from the file's `schema`:

<!-- console: evidence -->
```console
$ dhrithi slo data/slo-alert.json > out.json; echo "exit $?"
exit 1
$ grep -E '"(condition|breach|breach_rule)"' out.json
  "condition": "firing",
    "breach": true,
    "breach_rule": "threshold <= burn_rate",
    "breach": true,
```

The exit codes: `0` evaluated, clear or completed; `1` `definition_mismatch`, `firing` or `aborted`; `3`
`insufficient_traffic`.

## Two more questions the same module answers

The SLO module also evaluates an offline fault experiment (did it stop where it should, and how much did it expose?)
and aggregates CI fixture verdicts. They are covered in the [SLO reference](../reference/slo.md). A fixture result
always says `production_slo: "not_measured"`: passing tests says nothing about a production promise.

## Common mistakes

- **Changing the definition without changing its version.** Then last week's and this week's numbers look
  comparable when they are not. A new meaning of "good" needs a new `version`.
- **Writing the objective as a float.** `0.999` must be the string `"0.999"`. The arithmetic is exact only if the
  input is.
- **Reading `insufficient_traffic` as healthy.** It means the window cannot tell.

## What you learned

- Burn rate = bad fraction ÷ error budget, computed exactly; 0 eligible gives no rate.
- Counts taken under another SLI version are `definition_mismatch`.
- A two-window alert is `firing`, `clear` or `insufficient_traffic`, and a rate equal to the threshold breaches.

**Next:** [7. Did we break something that worked?](07-did-we-break-something.md). The design is in
[Observation windows and SLO](../concepts/observation-windows-and-slo.md).
