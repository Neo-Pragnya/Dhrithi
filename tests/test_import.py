"""DHR-WIRE AC03/AC04: decision import through the public importer, in memory and on disk."""

from __future__ import annotations

import json
import multiprocessing as mp
import threading
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi import EvidenceStore, ImportStatus, record_event
from tests.fixtures import wire, wire_text


def event(**over: Any) -> dict[str, Any]:
    return dict(wire("decision"), **over)


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EvidenceStore:
    if request.param == "memory":
        return EvidenceStore.memory("tenant-a")
    return EvidenceStore.open(tmp_path / "evidence.db", "tenant-a")


def test_accepted_then_dhr_wire_ac03_duplicate_returns_the_original_receipt(
    store: EvidenceStore,
) -> None:
    """DHR-WIRE-AC03: same producer and event ID with identical bytes → one logical event.

    The redelivery returns the original receipt (same sequence and digest); the pretty-printed
    fixture text in another key order is the same canonical event and also a duplicate.
    """
    first = record_event(store, wire_text("decision"))
    assert first.status is ImportStatus.ACCEPTED
    assert first.conflict is None
    again = record_event(store, wire_text("decision"))
    assert again.status is ImportStatus.DUPLICATE
    assert again.receipt == first.receipt
    reordered = json.dumps(dict(reversed(list(wire("decision").items()))))
    assert record_event(store, reordered).status is ImportStatus.DUPLICATE
    assert len(store.events()) == 1
    assert store.conflicts() == ()
    # E03: another event ID from the same producer is a new event.
    other = record_event(store, event(event_id="evt-005", action_id="action-005"))
    assert other.status is ImportStatus.ACCEPTED
    assert other.receipt.sequence > first.receipt.sequence


def test_dhr_wire_ac04_conflict_preserves_the_first_payload_and_keeps_a_record(
    store: EvidenceStore,
) -> None:
    """DHR-WIRE-AC04: same key, changed content → conflict; the original event is unchanged.

    The conflict record names the producer, event, both digests and the original sequence, and
    keeps the conflicting payload for investigation.
    """
    first = record_event(store, event())
    conflict = record_event(store, event(trace_id="trace-conflict"))
    assert conflict.status is ImportStatus.CONFLICT
    assert conflict.receipt == first.receipt
    rec = conflict.conflict
    assert rec is not None
    assert (rec.producer, rec.event_id) == ("fixture-runtime", "evt-004")
    assert rec.original_sequence == first.receipt.sequence
    assert rec.original_sha256 == first.receipt.payload_sha256
    assert rec.conflicting_sha256 == conflict.delivered_sha256 != rec.original_sha256
    stored = store.get("fixture-runtime", "evt-004")
    assert stored is not None and stored.payload["trace_id"] == "trace-17"
    (kept,) = store.conflicts()
    assert (
        kept.conflicting_payload is not None
        and kept.conflicting_payload["trace_id"] == "trace-conflict"
    )
    # A second identical conflicting delivery is recorded again: every delivery stays attributable.
    record_event(store, event(trace_id="trace-conflict"))
    assert len(store.conflicts()) == 2
    assert store.get("fixture-runtime", "nope") is None


def test_dhr_wire_ac03_ac04_persist_across_closing_and_reopening(tmp_path: Path) -> None:
    """Accepted events, conflicts and rejections survive closing and reopening the store file."""
    path = tmp_path / "evidence.db"
    with EvidenceStore.open(path, "tenant-a") as s:
        first = record_event(s, event())
        record_event(s, event(trace_id="trace-conflict"))
        with pytest.raises(dhrithi.ValidationError):
            record_event(s, '{"a":1,"a":2}')
    reopened = EvidenceStore.open(path, "tenant-a")
    again = record_event(reopened, event())
    assert again.status is ImportStatus.DUPLICATE
    assert again.receipt == first.receipt
    assert record_event(reopened, event(trace_id="x")).status is ImportStatus.CONFLICT
    assert len(reopened.conflicts()) == 2
    assert [r.code for r in reopened.rejections()] == ["duplicate_key"]
    reopened.close()
    with pytest.raises(dhrithi.StoreError):
        reopened.events()


def _deliver_on_own_handle(path: str, barrier: threading.Barrier, out: list[str]) -> None:
    s = EvidenceStore.open(path, "tenant-a")
    barrier.wait()
    out.append(record_event(s, wire_text("decision")).status.value)


def test_many_concurrent_writers_accept_exactly_once_threads(tmp_path: Path) -> None:
    """16 threads, each with its own connection, deliver the same event at once: one accepted."""
    for round_ in range(3):
        path = str(tmp_path / f"race-{round_}.db")
        EvidenceStore.open(path, "tenant-a").close()
        n = 16
        barrier, out = threading.Barrier(n), list[str]()
        threads = [
            threading.Thread(target=_deliver_on_own_handle, args=(path, barrier, out))
            for _ in range(n)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(out) == ["accepted"] + ["duplicate"] * (n - 1)


def test_shared_handle_across_threads_accepts_exactly_once() -> None:
    store = EvidenceStore.memory("tenant-a")
    barrier, out = threading.Barrier(24), list[str]()

    def go() -> None:
        barrier.wait()
        out.append(record_event(store, wire_text("decision")).status.value)

    threads = [threading.Thread(target=go) for _ in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out.count("accepted") == 1 and len(out) == 24


def _deliver_in_process(path: str, barrier: Any, queue: Any) -> None:
    s = EvidenceStore.open(path, "tenant-a")
    barrier.wait()
    queue.put(record_event(s, wire_text("decision")).status.value)


def test_many_concurrent_writer_processes_accept_exactly_once(tmp_path: Path) -> None:
    """8 separate processes on the same store file: exactly one `accepted`."""
    ctx = mp.get_context("spawn")
    path = str(tmp_path / "procs.db")
    EvidenceStore.open(path, "tenant-a").close()
    n = 8
    barrier, queue = ctx.Barrier(n), ctx.Queue()
    procs = [ctx.Process(target=_deliver_in_process, args=(path, barrier, queue)) for _ in range(n)]
    for p in procs:
        p.start()
    results = [queue.get(timeout=120) for _ in range(n)]
    for p in procs:
        p.join(timeout=120)
        assert p.exitcode == 0
    assert sorted(results) == ["accepted"] + ["duplicate"] * (n - 1)


def test_scope_isolates_tenants_and_pinned_deployments(tmp_path: Path) -> None:
    path = tmp_path / "scope.db"
    a, b = EvidenceStore.open(path, "tenant-a"), EvidenceStore.open(path, "tenant-b")
    assert record_event(a, event()).status is ImportStatus.ACCEPTED
    assert record_event(b, event()).status is ImportStatus.ACCEPTED
    pinned = EvidenceStore.open(path, "tenant-c", "guide-canary-02")
    with pytest.raises(dhrithi.StoreError) as exc:
        record_event(pinned, event())
    assert exc.value.code == "out_of_scope"
    assert [r.code for r in pinned.rejections()] == ["out_of_scope"]
    # tenant-a is used unpinned in this file, so a pinned handle on it is refused.
    with pytest.raises(dhrithi.StoreError) as mode:
        EvidenceStore.open(path, "tenant-a", "guide-canary-02")
    assert mode.value.code == "store_scope_mode_mismatch"
    # Unpinned: changing deployment_id under the same key is a conflict, not a second event.
    assert record_event(a, event(deployment_id="guide-canary-02")).status is ImportStatus.CONFLICT
    with pytest.raises(dhrithi.ValidationError) as bad:
        EvidenceStore.memory("not a tenant")
    assert bad.value.code == "invalid_identifier"


def test_rejections_keep_reason_and_raw_digest_but_no_payload(store: EvidenceStore) -> None:
    import hashlib

    bad = json.dumps(event(time="2026-02-30T00:00:00Z"))
    with pytest.raises(dhrithi.ValidationError) as exc:
        record_event(store, bad)
    assert exc.value.code == "invalid_time"
    (r,) = store.rejections()
    assert (r.code, r.producer, r.event_id) == ("invalid_time", "fixture-runtime", "evt-004")
    assert r.raw_sha256 == hashlib.sha256(bad.encode()).hexdigest()
    assert store.events() == ()


def test_import_joined_to_a_bundle(store: EvidenceStore) -> None:
    bundle = wire("contract")
    assert record_event(store, event(), bundle=bundle).status is ImportStatus.ACCEPTED
    with pytest.raises(dhrithi.ValidationError) as exc:
        record_event(store, event(event_id="evt-9", operation="search"), bundle=bundle)
    assert exc.value.code == "bundle_join_failed"
    assert exc.value.issues[0].path == "$.event.operation"


def test_newer_store_format_is_refused(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "future.db"
    EvidenceStore.open(path, "t").close()
    con = sqlite3.connect(path)
    con.execute("UPDATE dhrithi_meta SET value = '99' WHERE key = 'format_version'")
    con.commit()
    con.close()
    with pytest.raises(dhrithi.UnsupportedVersionError) as exc:
        EvidenceStore.open(path, "t")
    assert exc.value.code == "store_format_unsupported"


def test_on_disk_layout_is_the_documented_one(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "layout.db"
    s = EvidenceStore.open(path, "t")
    record_event(s, event())
    con = sqlite3.connect(path)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "dhrithi_meta",
        "decision_events",
        "decision_conflicts",
        "import_rejections",
        "dhrithi_scope_modes",
    } <= tables
    meta = dict(con.execute("SELECT key, value FROM dhrithi_meta").fetchall())
    assert meta == {"format": "dhrithi.store", "format_version": "4"}
    assert con.execute("SELECT tenant, mode FROM dhrithi_scope_modes").fetchall() == [
        ("t", "unpinned")
    ]
    con.close()


def test_same_event_cannot_be_accepted_twice_through_mixed_handles(tmp_path: Path) -> None:
    """Open question 2: a tenant is used pinned or unpinned in one file, fixed at its first write.
    Both handles open before any write; the second mode can neither accept nor read."""
    path = tmp_path / "mixed.db"
    unpinned = EvidenceStore.open(path, "tenant-a")
    pinned = EvidenceStore.open(path, "tenant-a", "guide-canary-01")
    assert record_event(unpinned, event()).status is ImportStatus.ACCEPTED
    with pytest.raises(dhrithi.StoreError) as exc:
        record_event(pinned, event())
    assert exc.value.code == "store_scope_mode_mismatch"
    assert "is used unpinned" in exc.value.message
    with pytest.raises(dhrithi.StoreError) as read:
        pinned.events()
    assert read.value.code == "store_scope_mode_mismatch"
    assert len(unpinned.events()) == 1


def test_two_pinned_deployments_work_side_by_side(tmp_path: Path) -> None:
    path = tmp_path / "pinned.db"
    a = EvidenceStore.open(path, "tenant-a", "dep-a")
    b = EvidenceStore.open(path, "tenant-a", "dep-b")
    assert record_event(a, event(deployment_id="dep-a")).status is ImportStatus.ACCEPTED
    assert record_event(b, event(deployment_id="dep-b")).status is ImportStatus.ACCEPTED
    assert [e.payload["deployment_id"] for e in a.events()] == ["dep-a"]
    assert [e.payload["deployment_id"] for e in b.events()] == ["dep-b"]


def test_record_event_logs_what_the_reader_refuses_but_not_what_never_becomes_text(
    store: EvidenceStore,
) -> None:
    """Pins the single-event path as its docstring states it (open question 9): a refusal by the
    strict reader or validator is logged; an event that cannot be turned into JSON text raises
    and leaves no rejection, while the batch path logs a non-UTF-8 delivery."""
    logged = [("{", "invalid_json"), ('{"x":1.5}', "float_not_allowed")]
    for text, code in logged:
        with pytest.raises(dhrithi.ValidationError) as e:
            record_event(store, text)
        assert e.value.code == code
    assert [r.code for r in store.rejections()] == [c for _, c in logged]
    unlogged: list[tuple[Any, str]] = [
        (b'{"x":"\xff"}', "invalid_json"),
        ('{"x":"\ud800"}', "invalid_json"),
        ({"x": {1, 2}}, "invalid_type"),
    ]
    for value, code in unlogged:
        with pytest.raises(dhrithi.ValidationError) as e:
            record_event(store, value)
        assert e.value.code == code
    assert [r.code for r in store.rejections()] == [c for _, c in logged]
    out = dhrithi.record_events(store, [b'{"x":"\xff"}'])
    assert tuple(out.statuses) == ("rejected",)
    assert [r.code for r in store.rejections()][-1] == "invalid_json"
    assert len(store.rejections()) == len(logged) + 1
