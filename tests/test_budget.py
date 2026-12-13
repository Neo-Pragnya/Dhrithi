"""DHR-BUDGET through the Python package: reservation, replay, identity conflict, settlement, fencing.

The cross-process race runs two separate Python processes, each with its own SQLite connection,
released together by a ``multiprocessing.Barrier`` against the last slot of a limit of 3.
"""

from __future__ import annotations

import json
import multiprocessing as mp
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi import (
    EvidenceStore,
    ObservationStatus,
    ReservationRequest,
    ReservationStatus,
    budget_state,
    grant_epoch,
    observe,
    reserve,
    settlement,
)
from tests.fixtures import FIXTURE_DIGEST

RUN = "guide-17"
RULE = "retrieval-attempt-ceiling"


def request(
    key: str, *, lease: str = "lease-a", epoch: int = 1, run: str = RUN, **over: Any
) -> ReservationRequest:
    fields: dict[str, Any] = {
        "producer": "fixture-runtime",
        "deployment_id": "guide-canary-01",
        "subject": "guide-agent",
        "release_id": "guide-r7",
        "bundle_sha256": FIXTURE_DIGEST,
        "run_id": run,
        "trace_id": "trace-17",
        "rule_id": RULE,
        "operation": "retrieve",
        "action_key": key,
        "action_id": f"action-{key}",
        "lease_id": lease,
        "epoch": epoch,
        "worker_id": f"worker-{lease}",
        "limit_inclusive": 3,
        "time": "2026-01-01T00:00:09Z",
    }
    fields.update(over)
    return ReservationRequest(**fields)


def settle(key: str, obs: str, *, lease: str = "lease-a", epoch: int = 1) -> dict[str, Any]:
    return settlement(RUN, key, obs, lease_id=lease, epoch=epoch, time="2026-01-01T00:00:10Z")


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EvidenceStore:
    if request.param == "memory":
        return EvidenceStore.memory("tenant-a")
    return EvidenceStore.open(tmp_path / "ledger.db", "tenant-a")


def used(store: EvidenceStore, run: str = RUN) -> int | None:
    return budget_state(store, run).used(RULE)


def test_admission_records_a_decision_event(store: EvidenceStore) -> None:
    out = reserve(store, request("k1"))
    assert out.status is ReservationStatus.ADMITTED
    assert out.new_reservation and out.admitted
    assert (out.used_before, out.used_after, out.used) == (0, 1, 1)
    assert out.decision is not None and out.decision["schema"] == "dhrithi.decision/1"
    assert out.decision["event_id"] == out.decision_id
    assert dhrithi.validate(out.decision).valid
    assert len(store.events()) == 1


def test_dhr_budget_ac02_retry_after_lost_ack_replays_the_prior_decision(
    store: EvidenceStore,
) -> None:
    """DHR-BUDGET-AC02: a retransmission with the same action key (new trace, time, worker) returns
    the recorded decision and reserves nothing new."""
    first = reserve(store, request("k1"))
    again = reserve(store, request("k1", trace_id="trace-retry", time="2026-01-01T00:01:00Z"))
    assert again.status is ReservationStatus.REPLAY
    assert not again.new_reservation
    assert again.decision_id == first.decision_id
    assert again.decision == first.decision
    assert used(store) == 1
    assert len(store.events()) == 1


def test_dhr_budget_ac03_same_key_different_request_is_an_identity_conflict(
    store: EvidenceStore,
) -> None:
    """DHR-BUDGET-AC03: the same action key with a different normalized request is refused as an
    identity conflict, and the count does not change."""
    reserve(store, request("k1"))
    out = reserve(store, request("k1", operation="write"))
    assert out.status is ReservationStatus.IDENTITY_CONFLICT
    assert not out.new_reservation
    assert used(store) == 1


def test_dhr_budget_ac04_timeout_after_dispatch_is_counted_once_and_terminal(
    store: EvidenceStore,
) -> None:
    """DHR-BUDGET-AC04: a timeout after confirmed dispatch consumes the attempt once; a later
    success does not overwrite it and a release cannot refund it."""
    reserve(store, request("k1"))
    assert observe(store, settle("k1", "dispatched")).status is ObservationStatus.RECORDED
    t = observe(store, settle("k1", "timeout"))
    assert (t.status, t.state, t.terminal, t.used) == (
        ObservationStatus.RECORDED,
        "settled",
        "timeout",
        1,
    )
    assert observe(store, settle("k1", "timeout")).status is ObservationStatus.DUPLICATE
    assert observe(store, settle("k1", "succeeded")).status is ObservationStatus.TERMINAL_CONFLICT
    assert observe(store, settle("k1", "released")).status is ObservationStatus.INVALID_STATE
    assert used(store) == 1


def test_rejection_has_its_own_decision_and_leaves_the_count(store: EvidenceStore) -> None:
    ids = {reserve(store, request(f"k{i}")).decision_id for i in range(3)}
    out = reserve(store, request("k4"))
    assert out.status is ReservationStatus.REJECTED
    assert out.admitted is False and not out.new_reservation
    assert out.decision_id not in ids
    assert out.decision is not None and out.decision["event_id"] == out.decision_id
    assert used(store) == 3


def test_release_before_dispatch_refunds_the_slot(store: EvidenceStore) -> None:
    reserve(store, request("k1"))
    out = observe(store, settle("k1", "released"))
    assert out.refunded and out.used == 0


def test_dhr_budget_fencing_rejects_a_stale_epoch(store: EvidenceStore) -> None:
    """DHR-BUDGET fencing: after a higher epoch is granted, writes carrying the old epoch are fenced."""
    assert grant_epoch(store, RUN, "lease-a") == 1
    reserve(store, request("k1", epoch=1))
    assert grant_epoch(store, RUN, "lease-a") == 2
    assert reserve(store, request("k2", epoch=1)).status is ReservationStatus.FENCED
    assert observe(store, settle("k1", "dispatched", epoch=1)).status is ObservationStatus.FENCED
    assert reserve(store, request("k2", epoch=2)).status is ReservationStatus.ADMITTED


def test_unsupported_unit_and_limit_mismatch_are_errors(store: EvidenceStore) -> None:
    with pytest.raises(dhrithi.ValidationError) as e:
        reserve(store, request("k1", unit="billable_tokens"))
    assert e.value.code == "unsupported_budget_unit"
    reserve(store, request("k1"))
    with pytest.raises(dhrithi.DhrithiError) as e2:
        reserve(store, request("k2", limit_inclusive=5))
    assert e2.value.code == "budget_limit_mismatch"
    assert used(store) == 1


def _race_worker(path: str, name: str, barrier: Any, jobs: Any, results: Any) -> None:
    store = EvidenceStore.open(path, "tenant-a")
    while (run := jobs.get()) is not None:
        barrier.wait()
        out = reserve(store, request(f"last-{name}", lease=f"lease-{name}", run=run))
        results.put((run, name, out.status.value, out.new_reservation))
    store.close()


def test_dhr_budget_ac01_two_processes_race_for_the_last_slot_sqlite(tmp_path: Path) -> None:
    """DHR-BUDGET-AC01: two worker processes, each with its own SQLite connection, are released by a
    barrier against the last of 3 slots, 200 times. Every round: exactly one new reservation, one
    rejection, final used count 3."""
    rounds = 200
    path = str(tmp_path / "race.db")
    parent = EvidenceStore.open(path, "tenant-a")
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(2)
    jobs = {n: ctx.Queue() for n in ("a", "b")}
    results = ctx.Queue()
    procs = [
        ctx.Process(target=_race_worker, args=(path, n, barrier, jobs[n], results), daemon=True)
        for n in ("a", "b")
    ]
    for p in procs:
        p.start()
    try:
        for r in range(rounds):
            run = f"race-{r}"
            for k in ("p1", "p2"):
                assert (
                    reserve(parent, request(k, lease="lease-p", run=run)).status
                    is ReservationStatus.ADMITTED
                )
            for q in jobs.values():
                q.put(run)
            got = [results.get(timeout=60) for _ in range(2)]
            assert {g[0] for g in got} == {run}
            statuses = sorted(g[2] for g in got)
            assert statuses == ["admitted", "rejected"], (run, got)
            assert sum(1 for g in got if g[3]) == 1
            assert used(parent, run) == 3
    finally:
        for q in jobs.values():
            q.put(None)
        for p in procs:
            p.join(timeout=30)
    assert all(p.exitcode == 0 for p in procs)
    parent.close()


def _first_open_worker(path: str, i: int, barrier: Any, results: Any) -> None:
    try:
        barrier.wait()
        store = EvidenceStore.open(path, "tenant-a")
        out = reserve(store, request(f"k{i}", lease=f"lease-{i}"))
        results.put((i, out.status.value))
        store.close()
    except Exception as exc:  # reported to the parent, which fails the test
        results.put((i, f"error: {exc}"))


def test_concurrent_first_open_across_processes_migrates_once(tmp_path: Path) -> None:
    """Four processes open a new SQLite file at the same moment and make the first ledger call:
    the first open (format 1) and migration 2 both succeed in every process, 10 rounds."""
    ctx = mp.get_context("spawn")
    for r in range(10):
        path = str(tmp_path / f"first-{r}.db")
        barrier = ctx.Barrier(4)
        results = ctx.Queue()
        procs = [
            ctx.Process(target=_first_open_worker, args=(path, i, barrier, results))
            for i in range(4)
        ]
        for p in procs:
            p.start()
        got = [results.get(timeout=60) for _ in procs]
        for p in procs:
            p.join(timeout=30)
        statuses = sorted(s for _, s in got)
        assert statuses == ["admitted", "admitted", "admitted", "rejected"], (r, got)
        store = EvidenceStore.open(path, "tenant-a")
        assert used(store) == 3
        store.close()


def test_budget_cli_reserve_observe_state(tmp_path: Path) -> None:
    from dhrithi import cli

    db = str(tmp_path / "cli.db")
    req_file = tmp_path / "req.json"
    req_file.write_text(json.dumps(request("k1").to_json()), "utf-8")
    cmd_file = tmp_path / "settle.json"
    cmd_file.write_text(json.dumps(settle("k1", "dispatched")), "utf-8")
    common = ["--store", db, "--tenant", "tenant-a"]
    assert cli.main(["budget", "grant-epoch", "--run", RUN, "--lease", "lease-a", *common]) == 0
    assert cli.main(["budget", "reserve", str(req_file), *common]) == 0
    assert cli.main(["budget", "reserve", str(req_file), *common]) == 0  # replay of an admission
    assert cli.main(["budget", "observe", str(cmd_file), *common]) == 0
    assert cli.main(["budget", "state", "--run", RUN, *common]) == 0
    for k in ("k2", "k3"):
        reserve(EvidenceStore.open(db, "tenant-a"), request(k))
    req_file.write_text(json.dumps(request("k4").to_json()), "utf-8")
    assert cli.main(["budget", "reserve", str(req_file), *common]) == 1  # rejected


def test_scope_mode_refusal_survives_close_and_reopen(tmp_path: Path) -> None:
    """Open question 2: the first ledger write fixes the tenant's mode in the file; the other mode
    is refused, also after closing and reopening, so the ceiling cannot be doubled."""
    db = tmp_path / "ledger.db"
    unpinned = EvidenceStore.open(db, "tenant-a")
    for k in ("k1", "k2", "k3"):
        assert reserve(unpinned, request(k)).status is ReservationStatus.ADMITTED
    unpinned.close()
    for _ in range(2):
        with pytest.raises(dhrithi.StoreError) as exc:
            EvidenceStore.open(db, "tenant-a", "guide-canary-01")
        assert exc.value.code == "store_scope_mode_mismatch"
        assert "is used unpinned" in exc.value.message
    again = EvidenceStore.open(db, "tenant-a")
    assert reserve(again, request("k4")).status is ReservationStatus.REJECTED
    assert used(again) == 3
    again.close()


def _mode_race_worker(path: str, i: int, barrier: Any, results: Any) -> None:
    deployment = None if i % 2 == 0 else "guide-canary-01"
    mode = "unpinned" if deployment is None else "pinned"
    try:
        barrier.wait()
        store = EvidenceStore.open(path, "tenant-a", deployment)
        out = reserve(store, request(f"k{i}", lease=f"lease-{i}"))
        results.put((mode, out.status.value))
        store.close()
    except dhrithi.StoreError as exc:
        results.put((mode, f"refused: {exc.code}"))
    except Exception as exc:  # reported to the parent, which fails the test
        results.put((mode, f"error: {exc}"))


def test_budget_ceiling_holds_when_pinned_and_unpinned_handles_race(tmp_path: Path) -> None:
    """Eight processes, half pinned and half unpinned, make the first ledger call on a new file at
    the same moment (so the format migration races too): exactly 3 admitted, all from one mode,
    and every handle of the other mode refused with store_scope_mode_mismatch. 10 rounds."""
    ctx = mp.get_context("spawn")
    for r in range(10):
        path = str(tmp_path / f"mode-{r}.db")
        barrier = ctx.Barrier(8)
        results = ctx.Queue()
        procs = [
            ctx.Process(target=_mode_race_worker, args=(path, i, barrier, results))
            for i in range(8)
        ]
        for p in procs:
            p.start()
        got = [results.get(timeout=60) for _ in procs]
        for p in procs:
            p.join(timeout=30)
        winners = {m for m, s in got if not s.startswith("refused")}
        assert len(winners) == 1, (r, got)
        (winner,) = winners
        assert sorted(s for m, s in got if m == winner) == ["admitted"] * 3 + ["rejected"]
        assert [s for m, s in got if m != winner] == ["refused: store_scope_mode_mismatch"] * 4
        deployment = None if winner == "unpinned" else "guide-canary-01"
        store = EvidenceStore.open(path, "tenant-a", deployment)
        assert used(store) == 3
        store.close()
