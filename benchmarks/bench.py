"""Dhrithi (Rust core) against the pure-Python reference functions of the specification.

    python benchmarks/bench.py --spec-vault PATH   # PATH holds Lab/check_specs.py

Measures, per operation, the median over several runs of: the reference function from
``Lab/check_specs.py`` (``content_digest``, ``coverage``, ``redelivery``), the same operation through
the public ``dhrithi`` API (Python → JSON text → Rust → JSON text → Python), and, from the
``bench`` example of ``dhrithi-core``, the Rust core alone (no Python, no bridge).

The work is not identical: the reference functions check only what their vectors need, while
Dhrithi also runs the strict reader, the full closed-schema validation and builds a full report
(and, on import, validates each event and keeps a rejection log). The numbers compare what a caller
of each gets. Writes ``benchmarks/results.json`` and ``benchmarks/RESULTS.md``.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import dhrithi

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WIRE = REPO / "conformance" / "wire"


def load_reference(vault: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_specs", vault / "Lab" / "check_specs.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def median_us(fn: Callable[[], object], iters: int, runs: int = 7) -> float:
    samples = []
    for _ in range(runs):
        t = time.perf_counter()
        for _ in range(iters):
            fn()
        samples.append((time.perf_counter() - t) * 1e6 / iters)
    return statistics.median(samples)


def wire(name: str) -> dict[str, Any]:
    out: dict[str, Any] = json.loads((WIRE / f"{name}.json").read_text())
    return out


def big_pair(n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = wire("contract")
    rule = bundle["rules"][0]
    bundle["rules"] = [dict(rule, rule_id=f"rule-{i}", limit_inclusive=i) for i in range(n)]
    receipt = wire("receipt")
    claim = receipt["coverage"][0]
    receipt["coverage"] = [dict(claim, rule_id=f"rule-{i}") for i in range(n)]
    receipt["deployment_id"] = "d"
    receipt["producer"] = "p"
    receipt["bundle_sha256"] = dhrithi.content_digest(bundle)
    return bundle, receipt


def events(n: int, distinct: int) -> list[dict[str, Any]]:
    base = wire("decision")
    return [dict(base, event_id=f"evt-{i % distinct}") for i in range(n)]


def native_numbers() -> dict[str, float] | None:
    try:
        proc = subprocess.run(
            ["cargo", "run", "-q", "--release", "-p", "dhrithi-core", "--example", "bench"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    out: dict[str, float] = json.loads(proc.stdout.strip().splitlines()[-1])
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--spec-vault", type=Path, required=True)
    opts = p.parse_args()
    ref = load_reference(opts.spec_vault)

    bundle, receipt = wire("contract"), wire("receipt")
    big_bundle, big_receipt = big_pair(1000)
    small_cov = {"bundle": bundle, "receipt": receipt, "expected_deployment": "guide-canary-01"}
    big_cov = {"bundle": big_bundle, "receipt": big_receipt, "expected_deployment": "d"}
    evs = events(10_000, 8_000)

    # Sanity: both sides agree on the answers being timed.
    assert ref.content_digest(bundle) == dhrithi.content_digest(bundle)
    assert ref.content_digest(big_bundle) == dhrithi.content_digest(big_bundle)
    assert (
        ref.coverage(big_cov)["status"]
        == dhrithi.assess_coverage(big_bundle, big_receipt, "d").status.value
    )
    ref_outcomes = ref.redelivery({"events": evs})["outcomes"]

    def rust_import(store_factory: Callable[[], dhrithi.EvidenceStore]) -> list[str]:
        store = store_factory()
        return [dhrithi.record_event(store, e).status.value for e in evs]

    assert rust_import(lambda: dhrithi.EvidenceStore.memory("bench")) == ref_outcomes

    rows: list[dict[str, Any]] = []

    def row(name: str, unit: str, reference: float, rust_api: float, native: float | None) -> None:
        rows.append(
            {
                "operation": name,
                "unit": unit,
                "reference_python_us": round(reference, 3),
                "dhrithi_api_us": round(rust_api, 3),
                "rust_core_only_us": None if native is None else round(native, 3),
                "api_speedup_vs_reference": round(reference / rust_api, 2),
            }
        )

    nat = native_numbers()
    get = (lambda k: nat[k]) if nat else (lambda k: None)

    small_copy = copy.deepcopy(bundle)
    row(
        "canonicalize + digest, fixture bundle (1 rule)",
        "per call",
        median_us(lambda: ref.content_digest(small_copy), 20_000),
        median_us(lambda: dhrithi.content_digest(small_copy), 20_000),
        get("digest_small_us"),
    )
    row(
        "canonicalize + digest, 1000-rule bundle",
        "per call",
        median_us(lambda: ref.content_digest(big_bundle), 50),
        median_us(lambda: dhrithi.content_digest(big_bundle), 50),
        get("digest_large_us"),
    )
    row(
        "coverage, fixture bundle + receipt (R01)",
        "per call",
        median_us(lambda: ref.coverage(small_cov), 20_000),
        median_us(lambda: dhrithi.assess_coverage(bundle, receipt, "guide-canary-01"), 20_000),
        get("coverage_small_us"),
    )
    row(
        "coverage, 1000-rule bundle + receipt",
        "per call",
        median_us(lambda: ref.coverage(big_cov), 30),
        median_us(lambda: dhrithi.assess_coverage(big_bundle, big_receipt, "d"), 30),
        get("coverage_large_us"),
    )
    ref_import = median_us(lambda: ref.redelivery({"events": evs}), 1, runs=5)
    api_import = median_us(
        lambda: rust_import(lambda: dhrithi.EvidenceStore.memory("bench")), 1, runs=5
    )
    row(
        "import 10,000 events (8,000 distinct), in memory",
        "per batch",
        ref_import,
        api_import,
        get("import_10k_memory_us"),
    )

    tmp = REPO / "target" / "bench-store"
    tmp.mkdir(parents=True, exist_ok=True)
    counter = iter(range(1_000_000))

    def sqlite_store() -> dhrithi.EvidenceStore:
        path = tmp / f"bench-{next(counter)}.db"
        return dhrithi.EvidenceStore.open(path, "bench")

    sqlite_import = median_us(lambda: rust_import(sqlite_store), 1, runs=3)
    rows.append(
        {
            "operation": "import 10,000 events into the SQLite store (synchronous=FULL, one transaction per event)",
            "unit": "per batch",
            "reference_python_us": None,
            "dhrithi_api_us": round(sqlite_import, 1),
            "rust_core_only_us": None,
            "api_speedup_vs_reference": None,
        }
    )
    for f in tmp.glob("bench-*"):
        f.unlink()

    machine = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "dhrithi": dhrithi.__version__,
        "build": "release (maturin develop --release)",
    }
    (HERE / "results.json").write_text(
        json.dumps({"machine": machine, "rows": rows}, indent=2) + "\n"
    )

    def fmt(v: float | None) -> str:
        if v is None:
            return "—"
        return f"{v:,.1f}" if v >= 100 else f"{v:.2f}"

    lines = [
        "# Benchmark results",
        "",
        "Measured by `make bench` (`benchmarks/bench.py`); medians of several runs, in microseconds.",
        f"Machine: {machine['platform']} ({machine['machine']}), Python {machine['python']}, dhrithi {machine['dhrithi']}, {machine['build']}.",
        "",
        "- **reference**: the specification's pure-Python function (`Lab/check_specs.py`).",
        "- **dhrithi API**: the same operation through the public Python API, including the JSON bridge.",
        "- **Rust core only**: the core crate alone (`cargo run --release -p dhrithi-core --example bench`).",
        "",
        "The work differs: Dhrithi also runs the strict reader and full closed-schema validation and builds",
        "a complete report; on import it validates every event and classifies it in a store. The reference",
        "functions check only what their vectors need.",
        "",
        "| Operation | Unit | Reference (µs) | dhrithi API (µs) | Rust core only (µs) | API speed-up |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        speed = (
            "—"
            if r["api_speedup_vs_reference"] is None
            else f"{r['api_speedup_vs_reference']:.2f}x"
        )
        lines.append(
            f"| {r['operation']} | {r['unit']} | {fmt(r['reference_python_us'])} | {fmt(r['dhrithi_api_us'])} | "
            f"{fmt(r['rust_core_only_us'])} | {speed} |"
        )
    slower = [
        r
        for r in rows
        if r["api_speedup_vs_reference"] is not None and r["api_speedup_vs_reference"] < 1
    ]
    core_slower = [
        r
        for r in rows
        if r["rust_core_only_us"] is not None
        and r["reference_python_us"] is not None
        and r["rust_core_only_us"] > r["reference_python_us"]
    ]
    lines += ["", "## Findings", ""]
    if slower:
        lines.append(
            f"- Through the Python API, Dhrithi is **slower** than the reference in {len(slower)} of "
            f"{sum(1 for r in rows if r['api_speedup_vs_reference'] is not None)} compared operations "
            "(speed-up below 1x). The JSON-text bridge (serialize in Python, parse strictly in Rust, "
            "serialize the report, parse it again in Python) costs more than the work itself."
        )
    if core_slower:
        names = "; ".join(r["operation"] for r in core_slower)
        lines.append(
            f"- The Rust core alone is also slower than the reference for: {names}. The reference's "
            "canonical form comes from CPython's C-implemented `json.dumps`; the core additionally runs "
            "the strict reader and closed-schema validation on every call."
        )
    lines.append(
        "- These rows time one call per record from Python objects. The bytes-in and batch entry "
        "points, which cross into Rust once, are faster than the reference; they are measured in "
        "`ledger-RESULTS.md`. Rust was chosen for the strict reader, one implementation behind every "
        "binding, and the store's correctness under concurrency (see `docs/adr/0001-rust-core.md`)."
    )
    lines.append(
        "- The SQLite figure is dominated by one durable (`synchronous=FULL`) transaction per event; "
        "the batch import (`record_events`) is measured in `ledger-RESULTS.md`."
    )
    lines.append("")
    (HERE / "RESULTS.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
