"""Ledger work package: the bytes-in and batch entry points give exactly the single-record answers.

The Stage A functions keep their results; these tests compare the new paths against the Stage A
native path (``_native.canonical`` / ``_native.validate`` / ``Store.record``) on the same inputs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import dhrithi
from dhrithi import EvidenceStore, ImportOutcome, _native, record_event
from dhrithi._bridge import result, to_text
from dhrithi.batch import as_bytes
from tests.fixtures import FIXTURE_DIGEST, wire, wire_text


def event(**over: Any) -> dict[str, Any]:
    return dict(wire("decision"), **over)


def stage_a_canonical(obj: Any) -> dict[str, str]:
    """The Stage A path: Python serializes, Rust parses, the envelope comes back as JSON."""
    out: dict[str, str] = result(_native.canonical(to_text(obj, str_is_text=False)))
    return out


def error_of(fn: Any, *args: Any) -> tuple[str, str, tuple[Any, ...]] | None:
    try:
        fn(*args)
    except dhrithi.DhrithiError as exc:
        return (exc.code, exc.message, exc.issues)
    return None


OUT_OF_PROFILE = [
    b'{"a":1,"a":1}',
    b'{"a":1.5}',
    b'{"a":"\\u00e9"}',
    '{"a":"é"}'.encode(),
    b'{"a":9007199254740992}',
    b'{"a":01}',
    b'{"a":1} x',
    b"[" * 40,
    b'{"a":"\xff"}',
    b"",
]


def test_digest_bytes_reproduces_the_fixture_digest() -> None:
    raw = wire_text("contract").encode()
    assert dhrithi.digest_bytes(raw) == FIXTURE_DIGEST
    canonical, digest = dhrithi.canonicalize_bytes(raw)
    assert digest == FIXTURE_DIGEST
    assert canonical == dhrithi.canonical_bytes(wire("contract"))


@pytest.mark.parametrize("raw", OUT_OF_PROFILE)
def test_bytes_paths_reject_what_the_stage_a_path_rejects(raw: bytes) -> None:
    stage_a = error_of(stage_a_canonical, raw)
    assert stage_a is not None
    # content_digest / canonical_bytes on bytes: identical exception to Stage A
    assert error_of(dhrithi.content_digest, raw) == stage_a
    assert error_of(dhrithi.canonical_bytes, raw) == stage_a
    # digest_bytes: same reason code (the UTF-8 message is the core's own)
    got = error_of(dhrithi.digest_bytes, raw)
    assert got is not None and got[0] == stage_a[0]


def test_dhr_provenance_ac04_duplicate_key_rejected_before_any_digest() -> None:
    """DHR-PROVENANCE-AC04 (bytes path): a duplicate key in the original bytes is rejected by the
    one-pass reader before a canonical form exists, so no digest is ever returned for it."""
    raw = wire_text("contract").replace('"subject"', '"subject": "x", "subject"', 1).encode()
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.digest_bytes(raw)
    assert exc.value.code == "duplicate_key"
    out = dhrithi.digest_many([raw, wire_text("contract").encode()])
    assert isinstance(out[0], dhrithi.ValidationError) and out[0].code == "duplicate_key"
    assert out[1] == FIXTURE_DIGEST


json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-(2**53) - 3, 2**53 + 3)
    | st.text(alphabet=st.characters(max_codepoint=0x80), max_size=6),
    lambda inner: (
        st.lists(inner, max_size=4)
        | st.dictionaries(st.text(alphabet='ab"\\\x01\x7f', max_size=3), inner, max_size=4)
    ),
    max_leaves=12,
)


@settings(max_examples=300, deadline=None)
@given(json_values)
def test_canonical_results_equal_the_stage_a_path(value: Any) -> None:
    """content_digest / canonical_bytes give byte-identical results (or identical errors) on
    Python values, JSON strings and JSON bytes."""
    for arg in (value, json.dumps(value, ensure_ascii=False).encode("utf-8", "surrogatepass")):
        try:
            expected: Any = stage_a_canonical(arg)
        except dhrithi.DhrithiError as exc:
            assert error_of(dhrithi.content_digest, arg) == (exc.code, exc.message, exc.issues)
            assert error_of(dhrithi.canonical_bytes, arg) == (exc.code, exc.message, exc.issues)
            continue
        assert dhrithi.content_digest(arg) == expected["sha256"]
        assert dhrithi.canonical_bytes(arg) == expected["canonical"].encode("ascii")
        if isinstance(arg, bytes):
            assert dhrithi.digest_bytes(arg) == expected["sha256"]


def stage_a_validate(record: Any, kind: str | None) -> dhrithi.ValidationReport:
    d = result(_native.validate(to_text(record), kind or ""))
    return dhrithi.ValidationReport(
        valid=d["valid"],
        kind=d["kind"],
        schema=d["schema"],
        issues=tuple(dhrithi.Issue(i["code"], i["path"], i["message"]) for i in d["issues"]),
    )


def validation_inputs() -> list[Any]:
    out: list[Any] = []
    for name in ("contract", "receipt", "decision"):
        rec = wire(name)
        out += [
            rec,
            wire_text(name),
            wire_text(name).encode(),
            dict(rec, schema=f"dhrithi.{name}/2"),
            dict(rec, extra=1),
            {k: v for k, v in rec.items() if k != "subject"},
            dict(rec, subject="has space"),
        ]
    out += [
        event(time="2026-02-30T00:00:00Z"),
        event(current=9, action="admit_before_dispatch"),
        {"schema": "other/1"},
        [1, 2],
        b'{"a":1,"a":2}',
        '{"a":"é"}'.encode(),
        b'{"schema":"dhrithi.decision/1",}',
    ]
    return out


@pytest.mark.parametrize("kind", [None, "decision", "contract"])
def test_validate_results_equal_the_stage_a_path(kind: str | None) -> None:
    for rec in validation_inputs():
        assert dhrithi.validate(rec, kind) == stage_a_validate(rec, kind), rec
        check = dhrithi.validate_bytes(as_bytes(rec), kind)
        if isinstance(rec, bytes) and not rec.isascii():
            assert not check.valid
            continue
        assert check.report() == stage_a_validate(rec, kind)
    batch = dhrithi.validate_many(validation_inputs(), kind)
    singles = [dhrithi.validate_bytes(as_bytes(r), kind) for r in validation_inputs()]
    assert [(c.valid, c.kind, c.sha256, c.codes) for c in batch] == [
        (c.valid, c.kind, c.sha256, c.codes) for c in singles
    ]


def test_validate_bytes_reports_a_digest_and_a_lazy_report() -> None:
    check = dhrithi.validate_bytes(wire_text("contract").encode())
    assert check.valid and check.kind == "contract" and check.sha256 == FIXTURE_DIGEST
    assert check.issues == () and check.codes == () and check.schema == "dhrithi.contract/1"
    assert "valid=True" in repr(check)
    bad = dhrithi.validate_bytes(b'{"a":1.5}')
    assert not bad.valid and bad.sha256 is None and bad.codes == ("float_not_allowed",)
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.validate_bytes(b"{}", "nonsense")
    assert exc.value.code == "invalid_request"
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.validate_many([b"{}"], "nonsense")
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.validate(b"{}", "nonsense")


def test_validate_many_handles_large_batches_in_order() -> None:
    recs = [json.dumps(event(event_id=f"evt-{i}")) for i in range(300)]
    recs[150] = '{"bad": 1.5}'
    out = dhrithi.validate_many(recs)
    assert [c.valid for c in out] == [i != 150 for i in range(300)]
    assert out[7].sha256 == dhrithi.content_digest(event(event_id="evt-7"))


# ── batch import ───────────────────────────────────────────────────────────────────────────────


@pytest.fixture(params=["memory", "sqlite"])
def store_pair(
    request: pytest.FixtureRequest, tmp_path: Path
) -> tuple[EvidenceStore, EvidenceStore]:
    if request.param == "memory":
        return EvidenceStore.memory("t"), EvidenceStore.memory("t")
    return EvidenceStore.open(tmp_path / "a.db", "t"), EvidenceStore.open(tmp_path / "b.db", "t")


def batch_events() -> list[Any]:
    base = wire("decision")
    evs: list[Any] = []
    for i in range(150):
        evs.append(dict(base, event_id=f"evt-{i % 100}"))  # 50 in-batch duplicates
    evs[120] = dict(base, event_id="evt-3", trace_id="trace-other")  # in-batch conflict
    evs[10] = dict(base, time="2026-02-30T00:00:00Z")  # invalid
    evs[11] = b'{"a":1,"a":2}'  # duplicate key
    evs[12] = '{"a":"\xe9"}'.encode()  # non-ASCII
    evs[13] = b'{"x":"\xff"}'  # not UTF-8
    evs[14] = wire_text("decision").encode()  # pretty bytes, same canonical as evt-4? (evt-004)
    return evs


def outcome_key(o: ImportOutcome | dhrithi.DhrithiError) -> Any:
    if isinstance(o, dhrithi.DhrithiError):
        return ("rejected", o.code)
    return (o.status.value, o.receipt, o.delivered_sha256, o.conflict)


def test_record_events_equals_one_by_one_import(
    store_pair: tuple[EvidenceStore, EvidenceStore],
) -> None:
    """Batch outcomes are in input order and identical to importing the same events one by one,
    including duplicates and a conflict inside the same batch."""
    a, b = store_pair
    evs = batch_events()
    batch = dhrithi.record_events(a, evs)
    singles: list[Any] = []
    for e in evs:
        try:
            singles.append(record_event(b, e))
        except dhrithi.DhrithiError as exc:
            singles.append(exc)
    assert len(batch) == len(evs)
    assert [outcome_key(o) for o in batch] == [outcome_key(o) for o in singles]
    assert batch.statuses[0] == "accepted" and batch.statuses[100] == "duplicate"
    assert batch.statuses[120] == "conflict" and batch.statuses[10] == "rejected"
    assert batch.counts()["rejected"] == 4
    assert [outcome_key(o) for o in batch[0:3]] == [outcome_key(o) for o in singles[0:3]]
    assert outcome_key(batch[-1]) == outcome_key(singles[-1])
    with pytest.raises(IndexError):
        batch[len(evs)]
    assert a.events() == b.events()
    assert a.conflicts() == b.conflicts()
    # Rejections: same codes and keys; the batch also logs the non-UTF-8 delivery, which the
    # single path refuses in Python before it reaches the store.
    ra = [(r.code, r.producer, r.event_id) for r in a.rejections()]
    rb = [(r.code, r.producer, r.event_id) for r in b.rejections()]
    assert [r for r in ra if r[0] != "invalid_json"] == [r for r in rb if r[0] != "invalid_json"]
    assert ra.count(("invalid_json", None, None)) == 1


def test_record_events_with_a_bundle_and_a_pinned_scope(tmp_path: Path) -> None:
    store = EvidenceStore.open(tmp_path / "s.db", "t", "guide-canary-01")
    bundle = wire("contract")
    out = dhrithi.record_events(
        store,
        [
            event(),
            event(event_id="e2", operation="search"),
            event(event_id="e3", deployment_id="x"),
        ],
        bundle=bundle,
    )
    assert out.statuses == ("accepted", "rejected", "rejected")
    second, third = out[1], out[2]
    assert isinstance(second, dhrithi.DhrithiError) and second.code == "bundle_join_failed"
    assert isinstance(third, dhrithi.DhrithiError) and third.code == "out_of_scope"
    bad_bundle = dict(bundle, rules=[])
    out2 = dhrithi.record_events(store, [event(event_id="e9")], bundle=bad_bundle)
    with pytest.raises(dhrithi.ValidationError) as exc:
        record_event(store, event(event_id="e9"), bundle=bad_bundle)
    assert isinstance(out2[0], dhrithi.DhrithiError) and out2[0].code == exc.value.code


def test_record_events_rejects_a_closed_store() -> None:
    s = EvidenceStore.memory("t")
    s.close()
    with pytest.raises(dhrithi.StoreError):
        dhrithi.record_events(s, [event()])


def test_normal_durability_is_an_explicit_option(tmp_path: Path) -> None:
    s = EvidenceStore.open(tmp_path / "n.db", "t", durability="normal")
    assert dhrithi.record_events(s, [event()]).statuses == ("accepted",)
    s.close()
    again = EvidenceStore.open(tmp_path / "n.db", "t")
    assert len(again.events()) == 1
    with pytest.raises(dhrithi.ValidationError) as exc:
        EvidenceStore.open(tmp_path / "x.db", "t", durability="sometimes")
    assert exc.value.code == "invalid_request"


CRASH = """
import os, sys, json
import dhrithi
store = dhrithi.EvidenceStore.open(sys.argv[1], "t")
base = json.loads(sys.argv[2])
out = dhrithi.record_events(store, [dict(base, event_id=f"evt-{i}") for i in range(500)])
assert out.counts() == {"accepted": 500}
sys.stdout.write("returned\\n"); sys.stdout.flush()
os._exit(0)   # no close, no cleanup: the process dies right after the call returned
"""


def test_accepted_batch_outcomes_survive_a_crash_after_return(tmp_path: Path) -> None:
    """Default durability: once record_events returned ``accepted``, the events are on disk even if
    the process dies immediately without closing the store."""
    path = tmp_path / "crash.db"
    proc = subprocess.run(
        [sys.executable, "-c", CRASH, str(path), json.dumps(wire("decision"))],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ},
    )
    assert proc.stdout.strip() == "returned"
    store = EvidenceStore.open(path, "t")
    assert len(store.events()) == 500
    assert dhrithi.record_events(store, [event(event_id="evt-0")]).statuses == ("duplicate",)


# ── coverage batch ─────────────────────────────────────────────────────────────────────────────


def test_assess_coverage_many_equals_single_assessments() -> None:
    bundle = wire("contract")
    receipt = wire("receipt")
    receipts: list[Any] = [
        receipt,
        dict(receipt, deployment_id="other"),
        dict(receipt, schema="dhrithi.receipt/2"),
        dict(receipt, coverage=[dict(receipt["coverage"][0], mode="observe")]),
        dict(receipt, extra=1),  # shape-invalid: raises in the single call
        wire_text("receipt").encode(),
    ]
    out = dhrithi.assess_coverage_many(bundle, receipts, "guide-canary-01")
    for rec, got in zip(receipts, out, strict=True):
        try:
            expected = dhrithi.assess_coverage(bundle, rec, "guide-canary-01")
        except dhrithi.DhrithiError as exc:
            assert isinstance(got, dhrithi.DhrithiError)
            assert (got.code, got.issues) == (exc.code, exc.issues)
            continue
        assert isinstance(got, dhrithi.CoverageSummary)
        assert got.status == expected.status
        assert got.report == expected
        assert repr(got).startswith("CoverageSummary(")
    per = dhrithi.assess_coverage_many(bundle, [receipt, receipt], ["guide-canary-01", "x"])
    assert [s.status.value for s in per if isinstance(s, dhrithi.CoverageSummary)] == [
        "supported",
        "identity_mismatch",
    ]
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.assess_coverage_many(bundle, [receipt], ["a", "b"])
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.assess_coverage_many(b"{", [receipt], "d")
    # An unsupported bundle major goes through the full path per receipt.
    bad = dhrithi.assess_coverage_many(dict(bundle, schema="dhrithi.contract/2"), [receipt], "d")
    assert isinstance(bad[0], dhrithi.CoverageSummary)
    assert bad[0].status.value == "unsupported_major"
