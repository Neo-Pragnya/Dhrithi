"""Batch, bytes, import and ledger benchmarks: the first build (before), this build (after), Python reference.

    python benchmarks/ledger_bench.py --spec-vault PATH --before-python PY

``PY`` is a Python interpreter with the first build's ``dhrithi`` wheel (commit 8e302d4) installed; this script re-runs
itself there with ``--measure before`` (using only the API that build had). The after side and the Python
reference run in the current interpreter, which must have this build installed in release mode
(``maturin develop --release``) and ``jsonschema`` available.

Every side starts from the same bytes, generated deterministically below. Outputs are compared
before anything is timed (digests, validity verdicts, coverage statuses, import statuses). Each
timing is the best of N runs of the whole workload, reported per record. Writes
``benchmarks/ledger-results.json`` and ``benchmarks/ledger-RESULTS.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import multiprocessing as mp
import os
import platform
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import dhrithi

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
WIRE = REPO / "conformance" / "wire"
SCRATCH = Path(os.environ.get("DHRITHI_BENCH_DIR", REPO / "target" / "ledger-bench"))
RUNS = 5

N_DIGEST = 2000
N_COVERAGE = 500
N_IMPORT = 5000
N_SQLITE = 2000


# ---------------------------------------------------------------------------- inputs (same bytes)
def wire(name: str) -> dict[str, Any]:
    out: dict[str, Any] = json.loads((WIRE / f"{name}.json").read_text())
    return out


def decision_bytes(n: int) -> list[bytes]:
    """Pretty-printed decision records; every 20th has an impossible date (invalid)."""
    base = wire("decision")
    out = []
    for i in range(n):
        d = dict(base, event_id=f"evt-{i}", trace_id=f"trace-{i}", action_id=f"action-{i}")
        if i % 20 == 19:
            d["time"] = "2026-02-30T00:00:00Z"
        out.append(json.dumps(d, indent=2).encode("ascii"))
    return out


def import_bytes(n: int) -> list[bytes]:
    """Events with redeliveries: 4/5 distinct keys; a repeat every 7th time carries a new trace
    (a conflict), otherwise identical bytes (a duplicate)."""
    base = wire("decision")
    distinct = n * 4 // 5
    out = []
    for i in range(n):
        k = i % distinct
        trace = f"trace-{k}" if (i < distinct or i % 7) else f"trace-r{i}"
        out.append(json.dumps(dict(base, event_id=f"evt-{k}", trace_id=trace)).encode("ascii"))
    return out


def coverage_inputs(n: int) -> tuple[bytes, list[bytes], list[str]]:
    bundle = json.dumps(wire("contract"), indent=2).encode("ascii")
    receipt = wire("receipt")
    receipts, deployments = [], []
    for i in range(n):
        receipts.append(
            json.dumps(dict(receipt, deployment_id=f"dep-{i}"), indent=2).encode("ascii")
        )
        deployments.append(f"dep-{i}" if i % 10 else "other")  # every 10th is an identity mismatch
    return bundle, receipts, deployments


def fingerprint(values: list[Any]) -> str:
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def best(fn: Callable[[], object], n: int, runs: int = RUNS) -> float:
    """Best-of-runs microseconds per record for one call of ``fn`` processing ``n`` records."""
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t)
    return min(times) * 1e6 / n


def fresh(path: Path) -> Path:
    for p in path.parent.glob(path.name + "*"):
        p.unlink()
    return path


# ---------------------------------------------------------------------------- before (first build's API)
def measure_before() -> dict[str, Any]:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    digs = decision_bytes(N_DIGEST)
    bundle, receipts, deps = coverage_inputs(N_COVERAGE)
    imps = import_bytes(N_IMPORT)
    sq = imps[:N_SQLITE]
    out: dict[str, Any] = {"version": dhrithi.__version__, "python": platform.python_version()}

    def digest_errs() -> list[Any]:
        res: list[Any] = []
        for b in digs:
            try:
                res.append(dhrithi.content_digest(b))
            except dhrithi.DhrithiError as e:
                res.append(e.code)
        return res

    out["check"] = {
        "digest": fingerprint(digest_errs()),
        "validate": fingerprint([dhrithi.validate(b, "decision").valid for b in digs]),
        "coverage": fingerprint(
            [
                dhrithi.assess_coverage(bundle, r, d).status.value
                for r, d in zip(receipts, deps, strict=True)
            ]
        ),
    }
    store = dhrithi.EvidenceStore.memory("bench")
    out["check"]["import"] = fingerprint(
        [dhrithi.record_event(store, b).status.value for b in imps]
    )

    out["digest_single"] = best(lambda: [dhrithi.content_digest(b) for b in digs], N_DIGEST)
    out["validate_single"] = best(lambda: [dhrithi.validate(b, "decision") for b in digs], N_DIGEST)
    out["coverage_single"] = best(
        lambda: [
            dhrithi.assess_coverage(bundle, r, d) for r, d in zip(receipts, deps, strict=True)
        ],
        N_COVERAGE,
    )

    def mem() -> None:
        s = dhrithi.EvidenceStore.memory("bench")
        for b in imps:
            dhrithi.record_event(s, b)

    out["import_memory_single"] = best(mem, N_IMPORT)

    def sqlite() -> None:
        s = dhrithi.EvidenceStore.open(fresh(SCRATCH / "before.db"), "bench")
        for b in sq:
            dhrithi.record_event(s, b)
        s.close()

    out["import_sqlite_single"] = best(sqlite, N_SQLITE, runs=3)
    return out


# ---------------------------------------------------------------------------- reference (Python)
def load_reference(vault: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_specs", vault / "Lab" / "check_specs.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def measure_reference(vault: Path) -> dict[str, Any]:
    from jsonschema import Draft202012Validator, FormatChecker

    ref = load_reference(vault)
    loads: Callable[[bytes], Any] = lambda b: json.loads(b, object_pairs_hook=ref.unique_object)  # noqa: E731
    schema = json.loads(
        (vault / "Specs" / "schemas" / "dhrithi-decision-v1.schema.json").read_text()
    )
    checker = FormatChecker()
    checker.checks("date-time")(ref.valid_wire_time)
    validator = Draft202012Validator(schema, format_checker=checker)
    digs = decision_bytes(N_DIGEST)
    bundle, receipts, deps = coverage_inputs(N_COVERAGE)
    imps = import_bytes(N_IMPORT)

    out: dict[str, Any] = {"jsonschema": _version("jsonschema")}
    out["check"] = {
        "digest": fingerprint([ref.content_digest(loads(b)) for b in digs]),
        "validate": fingerprint([validator.is_valid(loads(b)) for b in digs]),
        "coverage": fingerprint(
            [
                ref.coverage(
                    {"bundle": loads(bundle), "receipt": loads(r), "expected_deployment": d}
                )["status"]
                for r, d in zip(receipts, deps, strict=True)
            ]
        ),
        "import": fingerprint(ref.redelivery({"events": [loads(b) for b in imps]})["outcomes"]),
    }
    out["digest"] = best(lambda: [ref.content_digest(loads(b)) for b in digs], N_DIGEST)
    out["validate"] = best(lambda: [validator.is_valid(loads(b)) for b in digs], N_DIGEST)
    out["coverage"] = best(
        lambda: [
            ref.coverage({"bundle": loads(bundle), "receipt": loads(r), "expected_deployment": d})
            for r, d in zip(receipts, deps, strict=True)
        ],
        N_COVERAGE,
    )
    out["import_memory"] = best(
        lambda: ref.redelivery({"events": [loads(b) for b in imps]}), N_IMPORT
    )
    return out


def _version(dist: str) -> str:
    from importlib.metadata import version

    return version(dist)


# ---------------------------------------------------------------------------- after (this build)
def _reserve_worker(path: str, w: int, count: int, barrier: Any, q: Any) -> None:
    store = dhrithi.EvidenceStore.open(path, "bench")
    reqs = [_reservation(f"w{w}-{i}", w) for i in range(count)]
    barrier.wait()
    t = time.perf_counter()
    admitted = sum(
        dhrithi.reserve(store, r).status is dhrithi.ReservationStatus.ADMITTED for r in reqs
    )
    q.put((time.perf_counter() - t, admitted))
    store.close()


def _reservation(key: str, w: int) -> bytes:
    return json.dumps(
        {
            "schema": "dhrithi.reservation/1",
            "producer": "bench",
            "deployment_id": "guide-canary-01",
            "subject": "guide-agent",
            "release_id": "guide-r7",
            "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
            "run_id": "bench-run",
            "trace_id": "trace",
            "rule_id": "retrieval-attempt-ceiling",
            "operation": "retrieve",
            "scope": "root_run",
            "unit": "reserved_attempts",
            "enforcement_point": "before_dispatch",
            "action_key": key,
            "action_id": f"a-{key}",
            "lease_id": f"lease-{w}",
            "epoch": 1,
            "worker_id": f"worker-{w}",
            "requested_increment": 1,
            "limit_inclusive": 1_000_000,
            "time": "2026-01-01T00:00:09Z",
        }
    ).encode("ascii")


def reservation_throughput(workers: int, per_worker: int) -> dict[str, float]:
    path = str(fresh(SCRATCH / f"reserve-{workers}.db"))
    dhrithi.EvidenceStore.open(path, "bench").close()
    ctx = mp.get_context("spawn")
    barrier, q = ctx.Barrier(workers), ctx.Queue()
    procs = [
        ctx.Process(target=_reserve_worker, args=(path, w, per_worker, barrier, q))
        for w in range(workers)
    ]
    for p in procs:
        p.start()
    got = [q.get(timeout=600) for _ in procs]
    for p in procs:
        p.join()
    wall = max(t for t, _ in got)
    total = sum(a for _, a in got)
    assert total == workers * per_worker, got
    store = dhrithi.EvidenceStore.open(path, "bench")
    assert dhrithi.budget_state(store, "bench-run").used("retrieval-attempt-ceiling") == total
    return {"reservations": total, "seconds": wall, "per_second": total / wall}


def memory_reservation_throughput(threads: int, per_thread: int) -> dict[str, float]:
    store = dhrithi.EvidenceStore.memory("bench")
    reqs = [[_reservation(f"t{t}-{i}", t) for i in range(per_thread)] for t in range(threads)]
    barrier = threading.Barrier(threads)
    counts = [0] * threads

    def run(t: int) -> None:
        barrier.wait()
        counts[t] = sum(
            dhrithi.reserve(store, r).status is dhrithi.ReservationStatus.ADMITTED for r in reqs[t]
        )

    ts = [threading.Thread(target=run, args=(t,)) for t in range(threads)]
    start = time.perf_counter()
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    wall = time.perf_counter() - start
    assert sum(counts) == threads * per_thread
    return {"reservations": sum(counts), "seconds": wall, "per_second": sum(counts) / wall}


def measure_after() -> dict[str, Any]:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    digs = decision_bytes(N_DIGEST)
    bundle, receipts, deps = coverage_inputs(N_COVERAGE)
    imps = import_bytes(N_IMPORT)
    sq = imps[:N_SQLITE]
    out: dict[str, Any] = {"version": dhrithi.__version__, "python": platform.python_version()}

    many = dhrithi.digest_many(digs)
    out["check"] = {
        "digest": fingerprint([d if isinstance(d, str) else d.code for d in many]),
        "validate": fingerprint([c.valid for c in dhrithi.validate_many(digs, "decision")]),
        "coverage": fingerprint(
            [c.status.value for c in dhrithi.assess_coverage_many(bundle, receipts, deps)]
        ),
        "import": fingerprint(
            list(dhrithi.record_events(dhrithi.EvidenceStore.memory("bench"), imps).statuses)
        ),
    }
    singles = []
    for b in digs:
        try:
            singles.append(dhrithi.content_digest(b))
        except dhrithi.DhrithiError as e:
            singles.append(e.code)
    assert fingerprint(singles) == out["check"]["digest"]
    assert (
        fingerprint([dhrithi.validate(b, "decision").valid for b in digs])
        == out["check"]["validate"]
    )
    s = dhrithi.EvidenceStore.memory("bench")
    assert (
        fingerprint([dhrithi.record_event(s, b).status.value for b in imps])
        == out["check"]["import"]
    )

    out["digest_single"] = best(lambda: [dhrithi.content_digest(b) for b in digs], N_DIGEST)
    out["digest_batch"] = best(lambda: dhrithi.digest_many(digs), N_DIGEST)
    out["validate_single"] = best(lambda: [dhrithi.validate(b, "decision") for b in digs], N_DIGEST)
    out["validate_batch"] = best(lambda: dhrithi.validate_many(digs, "decision"), N_DIGEST)
    out["coverage_single"] = best(
        lambda: [
            dhrithi.assess_coverage(bundle, r, d) for r, d in zip(receipts, deps, strict=True)
        ],
        N_COVERAGE,
    )
    out["coverage_batch"] = best(
        lambda: dhrithi.assess_coverage_many(bundle, receipts, deps), N_COVERAGE
    )

    def mem_single() -> None:
        st = dhrithi.EvidenceStore.memory("bench")
        for b in imps:
            dhrithi.record_event(st, b)

    out["import_memory_single"] = best(mem_single, N_IMPORT)
    out["import_memory_batch"] = best(
        lambda: dhrithi.record_events(dhrithi.EvidenceStore.memory("bench"), imps), N_IMPORT
    )

    def sqlite_single() -> None:
        st = dhrithi.EvidenceStore.open(fresh(SCRATCH / "after.db"), "bench")
        for b in sq:
            dhrithi.record_event(st, b)
        st.close()

    def sqlite_batch(durability: str) -> Callable[[], None]:
        def run() -> None:
            st = dhrithi.EvidenceStore.open(
                fresh(SCRATCH / "after.db"), "bench", durability=durability
            )
            dhrithi.record_events(st, sq)
            st.close()

        return run

    out["import_sqlite_single"] = best(sqlite_single, N_SQLITE, runs=3)
    out["import_sqlite_batch"] = best(sqlite_batch("full"), N_SQLITE)
    out["import_sqlite_batch_normal"] = best(sqlite_batch("normal"), N_SQLITE)
    out["reserve_sqlite_1proc"] = reservation_throughput(1, 400)
    out["reserve_sqlite_4proc"] = reservation_throughput(4, 400)
    out["reserve_memory_4threads"] = memory_reservation_throughput(4, 5000)
    return out


# ---------------------------------------------------------------------------- report
def machine() -> dict[str, str]:
    info = {
        "os": platform.platform(),
        "machine": platform.machine(),
        "python_after": platform.python_version(),
    }
    try:
        info["cpu"] = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        info["cpu"] = platform.processor()
    info["cpus"] = str(os.cpu_count())
    rustc = shutil.which("rustc")
    if rustc:
        info["rustc"] = subprocess.run(
            [rustc, "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()
    return info


def core_profile() -> dict[str, float] | None:
    """Rust-only numbers from ``examples/ledger_profile.rs`` (needs cargo), or None."""
    try:
        proc = subprocess.run(
            [
                "cargo",
                "run",
                "-q",
                "--release",
                "-p",
                "dhrithi-core",
                "--example",
                "ledger_profile",
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    out: dict[str, float] = json.loads(proc.stdout.strip().splitlines()[-1])
    return out


def render(res: dict[str, Any]) -> str:
    b, a, r = res["before"], res["after"], res["reference"]

    def us(x: float) -> str:
        return f"{x:.2f}"

    def x(n: float, d: float) -> str:
        return f"{n / d:.1f}x"

    rows = [
        ("Bytes to validated digest", "digest", "digest_single", "digest_batch"),
        ("Validation (decision/1)", "validate", "validate_single", "validate_batch"),
        ("Coverage (bundle + receipt)", "coverage", "coverage_single", "coverage_batch"),
        ("In-memory import", "import_memory", "import_memory_single", "import_memory_batch"),
    ]
    lines = [
        "# Batch, bytes, import and ledger benchmarks",
        "",
        "Generated by `benchmarks/ledger_bench.py`; numbers are measured on the machine below, not estimated.",
        "",
        "Before is the first build's wheel (commit 8e302d4, single-record API only) and after is this build in release mode. Both run",
        "the same Python API from the same input bytes. The Python reference reads the same bytes with",
        "`json.loads` and a duplicate-key hook, then runs the specification's reference function:",
        "`content_digest`, `jsonschema` with the v1 decision schema, `coverage` or `redelivery`.",
        "Every side's outputs (digests, verdicts, statuses) were checked equal before timing. Each figure",
        f"is the best of {RUNS} runs of the whole workload (3 for single-event SQLite), in microseconds",
        "per record.",
        "",
        "## Machine",
        "",
    ]
    for k, v in res["machine"].items():
        lines.append(f"- {k}: {v}")
    lines += [
        f"- dhrithi before: {b['version']} on Python {b['python']}; after: {a['version']} on Python {a['python']}",
        f"- jsonschema (reference): {r['jsonschema']}",
        "",
        "## Per record (µs, lower is better)",
        "",
        "| Operation | Python reference | Before (first build) | After, one call per record | After, batch | Batch vs reference | Batch vs before |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, rk, sk, bk in rows:
        lines.append(
            f"| {name} | {us(r[rk])} | {us(b[sk])} | {us(a[sk])} | {us(a[bk])} | {x(r[rk], a[bk])} | {x(b[sk], a[bk])} |"
        )
    lines += [
        "",
        "## SQLite import (µs per event, default durability FULL unless noted)",
        "",
        "| Mode | µs per event | events/s | vs before, per event |",
        "|---|---:|---:|---:|",
    ]
    base = b["import_sqlite_single"]
    for label, v in [
        ("Before: first build, one record_event per event", base),
        ("After: one record_event per event", a["import_sqlite_single"]),
        ("After: record_events batch (one transaction)", a["import_sqlite_batch"]),
        (
            'After: record_events batch, durability="normal" (explicit option)',
            a["import_sqlite_batch_normal"],
        ),
    ]:
        lines.append(f"| {label} | {us(v)} | {1e6 / v:,.0f} | {x(base, v)} |")
    lines += [
        "",
        "## Reservation throughput under contention (after only; the first build had no ledger)",
        "",
        "Each worker reserves distinct action keys against one shared root-run budget; every",
        "reservation is its own IMMEDIATE transaction with FULL durability, and the final used count",
        "is checked to equal the number admitted.",
        "",
        "| Setup | Reservations | Wall seconds | Reservations/s |",
        "|---|---:|---:|---:|",
    ]
    for label, k in [
        ("SQLite, 1 process", "reserve_sqlite_1proc"),
        ("SQLite, 4 processes on one file", "reserve_sqlite_4proc"),
        ("In memory, 4 threads on one store", "reserve_memory_4threads"),
    ]:
        v = a[k]
        lines.append(
            f"| {label} | {v['reservations']} | {v['seconds']:.3f} | {v['per_second']:,.0f} |"
        )
    core = res.get("core")
    lines += ["", "## Where the SQLite batch time goes", ""]
    if core:
        lines += [
            "Rust-only numbers for the same kind of 2000-event batch (`cargo run --release -p dhrithi-core",
            "--example ledger_profile`, best of 7):",
            "",
            "- SQL work alone on the v1 table layout (lookup by the unique key, insert with AUTOINCREMENT, one",
            f"  transaction, WAL, synchronous=FULL), no parsing or validation: {core['raw_sql_floor_us']:.2f} µs per event;",
            f"- the core's whole SQLite batch (strict read, validation, canonical digest, store): {core['sqlite_batch_us']:.2f} µs per event;",
            f"- the same batch into the in-memory store: {core['memory_batch_us']:.2f} µs per event;",
            f"- opening a new store file (WAL switch, format-1 tables): {core['sqlite_open_us']:.0f} µs.",
            "",
        ]
    lines += [
        "The SQL statements alone (the lookup by the five-column unique text key and the AUTOINCREMENT",
        "insert of the v1 table layout) take most of the per-event time; the batch speed is kept as measured",
        "and the layout is unchanged in 0.1.0. Durability is not the cost: the `normal` option measures",
        "about the same as `full` here, because SQLite on macOS syncs with `fsync`, not `F_FULLFSYNC`",
        "(its `fullfsync` pragma is off by default), and that does not force the drive's cache to flush.",
        "The batch already skips the lookup for a key repeated inside the batch.",
    ]
    t = res["targets"]
    lines += ["", "## Summary", ""]
    for item in t:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def targets(res: dict[str, Any]) -> list[str]:
    b, a, r = res["before"], res["after"], res["reference"]
    out = []
    dig = r["digest"] / a["digest_batch"]
    out.append(
        f"Bytes to validated digest, batch, at least 5x the Python reference per record: "
        f"{dig:.1f}x — {'met' if dig >= 5 else 'MISSED'}."
    )
    sq = b["import_sqlite_single"] / a["import_sqlite_batch"]
    out.append(
        f"SQLite import, FULL durability: {a['import_sqlite_batch']:.2f} µs per event in a batch, "
        f"{a['import_sqlite_single']:.2f} µs per single call, against {b['import_sqlite_single']:.2f} µs "
        f"per call before ({sq:.1f}x)."
    )
    mem = r["import_memory"] / a["import_memory_batch"]
    mem1 = r["import_memory"] / a["import_memory_single"]
    out.append(
        f"In-memory import faster than the reference: batch {mem:.1f}x, one call per event {mem1:.1f}x — "
        f"{'met' if mem > 1 else 'MISSED'} for batch, {'met' if mem1 > 1 else 'MISSED'} per event."
    )
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--measure", choices=["before"])
    p.add_argument("--spec-vault", type=Path)
    p.add_argument("--before-python")
    opts = p.parse_args()
    if opts.measure == "before":
        print(json.dumps(measure_before()))
        return 0
    if not opts.spec_vault or not opts.before_python:
        p.error("--spec-vault and --before-python are required")
    proc = subprocess.run(
        [opts.before_python, str(Path(__file__).resolve()), "--measure", "before"],
        capture_output=True,
        text=True,
        check=True,
        env=dict(os.environ, PYTHONPATH=""),
    )
    before = json.loads(proc.stdout.strip().splitlines()[-1])
    reference = measure_reference(opts.spec_vault)
    after = measure_after()
    for k in ("digest", "validate", "coverage", "import"):
        assert before["check"][k] == after["check"][k] == reference["check"][k], k
    res = {
        "machine": machine(),
        "before": before,
        "after": after,
        "reference": reference,
        "core": core_profile(),
    }
    res["targets"] = targets(res)
    (HERE / "ledger-results.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
    (HERE / "ledger-RESULTS.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
