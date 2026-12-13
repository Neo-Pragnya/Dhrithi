"""Signals throughput: window projection and SLO evaluation, Dhrithi against a pure-Python reference.

    python benchmarks/signals_bench.py        # writes benchmarks/signals-results.json and signals-RESULTS.md

Both sides start from the same raw JSON bytes. The reference reads them with ``json.loads`` and a
duplicate-key hook, checks the shape (schema, field types, calendar-valid UTC times, ordering),
and computes with ``fractions.Fraction``. Dhrithi runs its strict reader, the closed-schema checks
and the exact arithmetic in Rust. Outputs are checked equal before anything is timed.

Columns: ``reference`` (pure Python), ``dhrithi API`` (bytes in → typed result), ``native call``
(the same native function on a ``str``, returning the JSON envelope; no Python result objects).
Every time is the best of N runs (the minimum, the least disturbed by the machine).
"""

from __future__ import annotations

import itertools
import json
import platform
import re
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import dhrithi
from dhrithi import _native

HERE = Path(__file__).resolve().parent
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DEFINITION = {
    "sli_id": "guide-good",
    "version": 2,
    "eligibility": "authorized query in the supported corpus",
    "good_event": "timely complete response with a current section reference",
}


# ── inputs ───────────────────────────────────────────────────────────────────────────────────────


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def obs_series(n: int) -> bytes:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    samples: list[list[Any]] = []
    req, err = 1000, 50
    for i in range(n):
        if i and i % 97 == 0:
            req, err = 3, 0  # a reset with no details
        elif i and i % 89 != 0:  # every 89th window is flat (zero traffic)
            req += 100 + i % 7
            err += i % 3
        samples.append([stamp(t0 + timedelta(minutes=i)), req, err])
    doc = {
        "schema": "dhrithi.obs-series/1",
        "signal": "guide-search",
        "as_of": stamp(t0 + timedelta(minutes=n - 1, seconds=20)),
        "freshness": {"profile_id": "replay-small", "version": 1, "max_age_s": 30},
        "samples": samples,
    }
    return json.dumps(doc, separators=(",", ":")).encode()


def slo_series(n: int) -> bytes:
    windows = [[0, 0] if i % 50 == 0 else [1000 + i % 400, (i * 7) % 13] for i in range(n)]
    doc = {
        "schema": "dhrithi.slo-series/1",
        "definition": DEFINITION,
        "objective": "0.999",
        "windows": windows,
    }
    return json.dumps(doc, separators=(",", ":")).encode()


def obs_window() -> bytes:
    end = "2026-01-01T00:05:00Z"
    doc = {
        "schema": "dhrithi.obs-window/1",
        "window_id": "w1",
        "signal": "guide-search",
        "start": "2026-01-01T00:00:00Z",
        "end": end,
        "as_of": "2026-01-01T00:05:10Z",
        "freshness": {"profile_id": "replay-small", "version": 1, "max_age_s": 30},
        "requests": {
            "start": {"value": 1000, "observed_at": "2026-01-01T00:00:00Z"},
            "end": {"value": 1100, "observed_at": end},
        },
        "errors": {
            "start": {"value": 50, "observed_at": "2026-01-01T00:00:00Z"},
            "end": {"value": 52, "observed_at": end},
        },
    }
    return json.dumps(doc, separators=(",", ":")).encode()


def slo_window() -> bytes:
    doc = {
        "schema": "dhrithi.slo-window/1",
        "definition": DEFINITION,
        "objective": "0.999",
        "window": {
            "window_id": "w",
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-01T01:00:00Z",
            "revision": "rel-7",
            "sli_id": "guide-good",
            "sli_version": 2,
            "eligible": 1000,
            "bad": 6,
        },
    }
    return json.dumps(doc, separators=(",", ":")).encode()


# ── the pure-Python reference ────────────────────────────────────────────────────────────────────


def strict_loads(raw: bytes) -> Any:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in items:
            if k in out:
                raise ValueError(f"duplicate key {k}")
            out[k] = v
        return out

    def no_float(s: str) -> Any:
        raise ValueError("float")

    return json.loads(raw, object_pairs_hook=pairs, parse_float=no_float)


def epoch(s: str) -> int:
    if not isinstance(s, str) or not TIME.match(s):
        raise ValueError("time")
    return int(datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).timestamp())


def ref_obs_series(raw: bytes) -> dict[str, Any]:
    d = strict_loads(raw)
    if d.get("schema") != "dhrithi.obs-series/1" or set(d) != {
        "schema",
        "signal",
        "as_of",
        "freshness",
        "samples",
    }:
        raise ValueError("shape")
    as_of = epoch(d["as_of"])
    max_age = d["freshness"]["max_age_s"]
    rows = []
    last = None
    for s in d["samples"]:
        t, r, e = s
        if type(r) is not int or type(e) is not int or r < 0 or e < 0:
            raise ValueError("sample")
        t = epoch(t)
        if last is not None and t <= last:
            raise ValueError("order")
        last = t
        rows.append((r, e))
    status, req, err = [], [], []
    for (r0, e0), (r1, e1) in itertools.pairwise(rows):
        rd, ed = r1 - r0, e1 - e0
        if rd < 0 or ed < 0 or ed > rd:
            status.append("i")
            req.append(None)
            err.append(None)
        else:
            status.append("z" if rd == 0 else "m")
            req.append(rd)
            err.append(ed)
    age = as_of - (last or 0)
    fresh = "unknown" if age < 0 else ("fresh" if age <= max_age else "stale")
    return {"status": "".join(status), "requests": req, "errors": err, "freshness": fresh}


def ref_slo_series(raw: bytes) -> list[str | None]:
    d = strict_loads(raw)
    if d.get("schema") != "dhrithi.slo-series/1":
        raise ValueError("shape")
    objective = Fraction(d["objective"])
    if not 0 < objective < 1:
        raise ValueError("objective")
    allowed = 1 - objective
    out: list[str | None] = []
    for w in d["windows"]:
        eligible, bad = w
        if type(eligible) is not int or type(bad) is not int or not 0 <= bad <= eligible:
            raise ValueError("window")
        out.append(None if eligible == 0 else str(Fraction(bad, eligible) / allowed))
    return out


def ref_obs_window(raw: bytes) -> tuple[str, str | None]:
    d = strict_loads(raw)
    if d.get("schema") != "dhrithi.obs-window/1":
        raise ValueError("shape")
    as_of, start, end = epoch(d["as_of"]), epoch(d["start"]), epoch(d["end"])
    if end <= start:
        raise ValueError("window")
    max_age = d["freshness"]["max_age_s"]
    r, e = d["requests"], d["errors"]
    deltas = []
    stale = False
    for c in (r, e):
        s, en = c["start"], c["end"]
        if s is None or en is None:
            return ("unknown", None)
        if as_of - epoch(en["observed_at"]) > max_age:
            stale = True
        epoch(s["observed_at"])
        if en["value"] < s["value"] and c.get("reset") is None:
            return ("incomplete", None)
        deltas.append(en["value"] - s["value"])
    rd, ed = deltas
    if ed > rd:
        return ("incomplete", None)
    if stale:
        return ("stale", None)
    if rd == 0:
        return ("zero_traffic", None)
    return ("measured", str(Fraction(ed, rd)))


def ref_slo_window(raw: bytes) -> tuple[str, str | None]:
    d = strict_loads(raw)
    if d.get("schema") != "dhrithi.slo-window/1":
        raise ValueError("shape")
    w, df = d["window"], d["definition"]
    epoch(w["start"])
    epoch(w["end"])
    if (w["sli_id"], w["sli_version"]) != (df["sli_id"], df["version"]):
        return ("definition_mismatch", None)
    if w["eligible"] == 0:
        return ("insufficient_traffic", None)
    allowed = 1 - Fraction(d["objective"])
    return ("evaluated", str(Fraction(w["bad"], w["eligible"]) / allowed))


# ── timing ───────────────────────────────────────────────────────────────────────────────────────


def best_us(fn: Callable[[], object], iters: int, runs: int) -> float:
    best = float("inf")
    for _ in range(runs):
        t = time.perf_counter()
        for _ in range(iters):
            fn()
        best = min(best, (time.perf_counter() - t) * 1e6 / iters)
    return best


def case(
    name: str,
    raw: bytes,
    ref: Callable[[bytes], object],
    api: Callable[[bytes], object],
    native: Callable[[str], object],
    iters: int,
    runs: int,
) -> dict[str, Any]:
    text = raw.decode()
    t_ref = best_us(lambda: ref(raw), iters, runs)
    t_api = best_us(lambda: api(raw), iters, runs)
    t_nat = best_us(lambda: native(text), iters, runs)
    return {
        "case": name,
        "bytes": len(raw),
        "reference_us": round(t_ref, 2),
        "api_us": round(t_api, 2),
        "native_us": round(t_nat, 2),
        "api_speedup": round(t_ref / t_api, 2),
        "native_speedup": round(t_ref / t_nat, 2),
    }


def check_equal() -> None:
    for n in (10, 1_000, 10_000):
        raw = obs_series(n)
        s = dhrithi.project_series(raw)
        mine = {
            "status": s.status,
            "requests": list(s.requests),
            "errors": list(s.errors),
            "freshness": s.latest_freshness,
        }
        assert mine == ref_obs_series(raw), f"obs series {n} differs"
        raw = slo_series(n)
        assert list(dhrithi.evaluate_slo_series(raw).burn_rate) == ref_slo_series(raw), n
    p = dhrithi.project_window(obs_window())
    assert (str(p.status), p.error_fraction and p.error_fraction.reduced) == ref_obs_window(
        obs_window()
    )
    w = dhrithi.evaluate_slo_window(slo_window())
    assert (str(w.status), w.burn_rate and w.burn_rate.reduced) == ref_slo_window(slo_window())


def tool_version(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> int:
    check_equal()
    rows = []
    sig = lambda op: lambda t: _native.signal(op, t)  # noqa: E731
    for n, iters, runs in ((1_000, 20, 7), (10_000, 3, 7), (100_000, 1, 5)):
        rows.append(
            case(
                f"window projection, series of {n:,} samples",
                obs_series(n),
                ref_obs_series,
                dhrithi.project_series,
                sig("obs_series"),
                iters,
                runs,
            )
        )
        rows.append(
            case(
                f"SLO burn rate, {n:,} windows",
                slo_series(n),
                ref_slo_series,
                dhrithi.evaluate_slo_series,
                sig("slo_series"),
                iters,
                runs,
            )
        )
    rows.append(
        case(
            "one observation window",
            obs_window(),
            ref_obs_window,
            dhrithi.project_window,
            sig("obs_window"),
            2_000,
            7,
        )
    )
    rows.append(
        case(
            "one SLO window",
            slo_window(),
            ref_slo_window,
            dhrithi.evaluate_slo_window,
            sig("slo_window"),
            2_000,
            7,
        )
    )
    machine = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "dhrithi": dhrithi.__version__,
        "rustc": tool_version(["rustc", "--version"]),
        "build": "release (maturin develop --release)",
    }
    out = {"machine": machine, "results": rows}
    (HERE / "signals-results.json").write_text(json.dumps(out, indent=2) + "\n", "utf-8")
    write_markdown(out)
    print(json.dumps(out, indent=2))
    return 0


def write_markdown(out: dict[str, Any]) -> None:
    m = out["machine"]
    lines = [
        "# Signals benchmarks (DHR-OBS window projection, DHR-SLO evaluation)",
        "",
        "Generated by `benchmarks/signals_bench.py` (run `make bench-signals`). Synthetic inputs only.",
        "",
        f"Machine: {m['platform']} ({m['machine']}), Python {m['python']}, {m['rustc']}, "
        f"dhrithi {m['dhrithi']}, {m['build']}.",
        "",
        "Both sides start from the same raw JSON bytes. Outputs were checked equal before timing",
        "(series of 10, 1,000 and 10,000; the single-window cases). Times are the best of N runs, in",
        "microseconds per call. Speed-up = reference time / Dhrithi time (above 1 means Dhrithi is faster).",
        "",
        "| Case | Input bytes | Reference (Python) µs | dhrithi API µs | native call µs | API speed-up | native speed-up |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in out["results"]:
        lines.append(
            f"| {r['case']} | {r['bytes']:,} | {r['reference_us']:,} | {r['api_us']:,} | "
            f"{r['native_us']:,} | {r['api_speedup']}x | {r['native_speedup']}x |"
        )
    slower = [r["case"] for r in out["results"] if r["api_speedup"] < 1]
    lines += [
        "",
        "## Where Dhrithi is slower",
        "",
        (
            "Through the public API, Dhrithi is slower than the reference on: "
            + "; ".join(slower)
            + "."
            if slower
            else "Through the public API, Dhrithi is not slower than the reference on any case measured here."
        ),
        "",
        "## What the comparison does and does not show",
        "",
        "- The reference checks less than Dhrithi: it does not reject unknown fields, non-ASCII text or unsafe",
        "  integers, and its time check uses a regular expression and `strptime`. Dhrithi runs the full",
        "  strict reader and the closed-schema checks.",
        "- `dhrithi API` includes building the typed Python result (for a series, tuples of every delta or",
        "  burn rate). `native call` is the Rust work plus the JSON envelope, without Python result objects.",
        "- The single-window rows are dominated by fixed per-call costs (argument conversion, the envelope,",
        "  `json.loads` of the result in Python), which is why the batch entry points exist.",
        "- These are microbenchmarks on one machine; they say nothing about a production telemetry pipeline.",
        "",
    ]
    (HERE / "signals-RESULTS.md").write_text("\n".join(lines), "utf-8")


if __name__ == "__main__":
    sys.exit(main())
