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
