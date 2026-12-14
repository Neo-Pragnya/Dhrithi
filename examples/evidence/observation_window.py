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
