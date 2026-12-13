"""DHR-BIND through the public Python API."""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi import BindStatus, _native
from tests.signals_fixtures import CAP_SHA, bind_request


def test_dhr_bind_ac01_same_digest_two_grants_only_second_rejected() -> None:
    r = dhrithi.bind_capability(bind_request())
    a, b = r.bindings
    assert a.status is BindStatus.BOUND
    assert a.bound_operations == ("read-section",)  # the optional operation lacks its scope
    assert b.status is BindStatus.REJECTED
    assert b.missing_scopes == ("feedback.read",)
    assert [x.code for x in b.reasons] == ["missing_scope"]
    assert b.reasons[0].detail["operation"] == "read-section"
    assert b.effective_scopes == ("corpus.read",)
    assert r.raw["pins"]["capability_sha256"] == CAP_SHA


def test_dhr_bind_ac02_unknown_protocol_major_leaves_binding_unresolved() -> None:
    r = dhrithi.bind_capability(bind_request(major=2))
    assert {b.status for b in r.bindings} == {BindStatus.UNRESOLVED}
    assert r.supported_majors == (1,)
    first = r.bindings[0].reasons[0]
    assert first.code == "unsupported_protocol_major"
    assert first.detail["supported_majors"] == [1]


def test_all_rejection_reasons_are_retained() -> None:
    req = bind_request()
    req["artifact"]["capability_sha256"] = "2" * 64
    req["runtime"]["loaded_bundle_sha256"] = "3" * 64
    req["runtime"]["operations"] = []
    codes = [x.code for x in dhrithi.bind_capability(req).bindings[1].reasons]
    assert codes == [
        "capability_digest_mismatch",
        "bundle_digest_mismatch",
        "runtime_operation_unsupported",
        "missing_scope",
    ]


def test_dhr_bind_ac03_read_by_run_id_twice_without_second_execution() -> None:
    reg = dhrithi.BindingRegistry()
    first = reg.bind("run-42", bind_request())
    assert first.outcome == "executed"
    one, two = reg.result("run-42"), reg.result("run-42")
    assert one is not None and two is not None
    assert one.result.raw == two.result.raw == first.result.raw
    assert one.outcome == "stored"
    assert reg.bind("run-42", bind_request()).outcome == "replayed"
    conflict = reg.bind("run-42", bind_request(major=2))
    assert conflict.outcome == "run_id_conflict"
    assert conflict.result.raw == first.result.raw
    assert reg.executions == 1
    assert reg.result("run-never") is None
    with pytest.raises(dhrithi.ValidationError):
        reg.result("not a run id")


def test_racing_threads_execute_one_binding() -> None:
    reg = dhrithi.BindingRegistry()
    barrier = threading.Barrier(8)
    outcomes: list[str] = []

    def worker() -> None:
        barrier.wait()
        outcomes.append(reg.bind("run-race", bind_request()).outcome)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["executed"] + ["replayed"] * 7
    assert reg.executions == 1


def _format_version(path: Path) -> str:
    # Read from a child process: opening the file with Python's own sqlite3 library in this process
    # while a store handle is open would mix two SQLite copies (see "Evidence store" in docs/reference/python-api.md).
    code = (
        "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); "
        "print(c.execute(\"SELECT value FROM dhrithi_meta WHERE key = 'format_version'\").fetchone()[0])"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, str(path)], check=True, capture_output=True, text=True
    )
    return out.stdout.strip()


def test_dhr_bind_ac03_result_by_run_id_survives_closing_and_reopening_the_store(
    tmp_path: Path,
) -> None:
    """DHR-BIND-AC03 with the persistent backend: read twice by run ID after a restart."""
    path = tmp_path / "bind.db"
    with dhrithi.EvidenceStore.open(path, "tenant-a", "dep-1") as store:
        reg = dhrithi.BindingRegistry(store)
        assert reg.result("run-42") is None
        assert _format_version(path) == "1"  # a read never migrates
        first = reg.bind("run-42", bind_request())
        assert first.outcome == "executed"
        assert reg.executions == 1
        assert _format_version(path) == str(_native.store_format_version())
    del reg  # nothing of the first process survives but the file

    with dhrithi.EvidenceStore.open(path, "tenant-a", "dep-1") as store:
        reg = dhrithi.BindingRegistry(store)
        one, two = reg.result("run-42"), reg.result("run-42")
        assert one is not None and two is not None
        assert one.outcome == two.outcome == "stored"
        assert one.result.raw == two.result.raw == first.result.raw
        assert one.request_sha256 == first.request_sha256
        assert reg.bind("run-42", bind_request()).outcome == "replayed"
        conflict = reg.bind("run-42", bind_request(major=2))
        assert conflict.outcome == "run_id_conflict"
        assert conflict.result.raw == first.result.raw
        assert reg.executions == 0
    with pytest.raises(dhrithi.StoreError):
        reg.result("run-42")  # the store is closed


def test_store_backed_registry_matches_the_in_memory_one(tmp_path: Path) -> None:
    mem = dhrithi.BindingRegistry().bind("r1", bind_request())
    in_memory_store = dhrithi.BindingRegistry(dhrithi.EvidenceStore.memory("t")).bind(
        "r1", bind_request()
    )
    with dhrithi.EvidenceStore.open(tmp_path / "s.db", "t") as store:
        stored = dhrithi.BindingRegistry(store).bind("r1", bind_request())
    assert mem.result.raw == in_memory_store.result.raw == stored.result.raw
    assert mem.request_sha256 == stored.request_sha256


def _bind_in_process(path: str, barrier: Any, queue: Any) -> None:
    barrier.wait()
    with dhrithi.EvidenceStore.open(path, "t") as store:
        queue.put(dhrithi.BindingRegistry(store).bind("run-race", bind_request()).outcome)


def test_racing_processes_execute_one_stored_binding(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    path = str(tmp_path / "race.db")
    barrier, queue = ctx.Barrier(4), ctx.Queue()
    procs = [ctx.Process(target=_bind_in_process, args=(path, barrier, queue)) for _ in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
    outcomes = sorted(queue.get(timeout=5) for _ in procs)
    assert outcomes == ["executed"] + ["replayed"] * 3
