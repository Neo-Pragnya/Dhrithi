"""DHR-BIND through the public Python API."""

from __future__ import annotations

import threading

import pytest

import dhrithi
from dhrithi import BindStatus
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
