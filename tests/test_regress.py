"""DHR-REGRESS and INT-QUALITY-AC04 through the public Python API, on the four synthetic guide
cases."""

from __future__ import annotations

import pytest

import dhrithi
from dhrithi import VerdictStatus
from tests.signals_fixtures import candidate, lab_case, response, tool

TIMEOUT = tool("e1", "primary", "timeout", 3)


def case(name: str) -> dhrithi.RegressionCase:
    return dhrithi.sanitize_candidate(candidate(name))


def test_sanitizer_never_copies_raw_prompts() -> None:
    raw = lab_case("late") | {"prompt": "private user words", "user": "someone"}
    raw["events"][0]["attributes"] = {"token": "x"}
    c = dhrithi.sanitize_candidate(candidate("late", raw))
    text = dhrithi.canonical_bytes(c.to_json()).decode()
    assert "private user words" not in text and "someone" not in text
    assert {"$.raw.prompt", "$.raw.user", "$.raw.events[0].attributes"} <= set(c.dropped_fields)
    assert c.raw["synthetic_request"] == "Find guide section G-17"
    assert c.input_sha256 == dhrithi.content_digest(c.raw["input"])


def test_dhr_regress_ac01_late_mirror_keeps_historical_characterization_failing() -> None:
    r = dhrithi.evaluate_case(
        case("late"),
        {"kind": "full_recovery", "expected": "fail", "layer": "historical_characterization"},
    )
    assert r.verdict is VerdictStatus.FAIL
    assert r.holds is True
    assert "after_deadline" in r.reasons
    ok = dhrithi.evaluate_case(case("recovered"), {"kind": "full_recovery", "expected": "pass"})
    assert ok.verdict is VerdictStatus.PASS


def test_dhr_regress_ac02_partial_by_deadline_after_unusable_mirror_passes() -> None:
    stale_mirror = tool("e2", "mirror", "found", 7, revision="r6", section="G-17")
    fixed = {
        "candidate_id": "fixed",
        "events": [TIMEOUT, stale_mirror, response("e3", "partial", 9)],
    }
    r = dhrithi.evaluate_case(
        case("stale"),
        {"kind": "degraded_outcome", "expected": "pass", "layer": "product_behavior"},
        fixed,
    )
    assert r.verdict is VerdictStatus.PASS
    assert r.holds is True
    old = {
        "candidate_id": "historical",
        "events": [TIMEOUT, stale_mirror, response("e3", "full", 9, revision="r6", section="G-17")],
    }
    bad = dhrithi.evaluate_case(
        case("stale"), {"kind": "degraded_outcome", "expected": "pass"}, old
    )
    assert bad.verdict is VerdictStatus.FAIL
    assert "response_stale_revision" in bad.reasons


def test_dhr_regress_ac03_always_partial_fails_positive_control() -> None:
    mirror = tool("e2", "mirror", "found", 7, revision="r7", section="G-17")
    always_partial = {
        "candidate_id": "always-partial",
        "events": [TIMEOUT, mirror, response("e3", "partial", 8)],
    }
    r = dhrithi.evaluate_case(
        case("recovered"),
        {"kind": "full_answer_control", "expected": "pass", "layer": "positive_control"},
        always_partial,
    )
    assert r.verdict is VerdictStatus.FAIL
    assert r.holds is False
    assert "partial_where_full_required" in r.reasons


def _review(sha: str, expected: str, incident: str) -> dict[str, object]:
    return {
        "schema": "dhrithi.oracle-review/1",
        "case_id": "stale",
        "input_sha256": sha,
        "oracle": {"kind": "degraded_outcome", "expected": expected, "layer": "product_behavior"},
        "reviewer": "requirement-owner",
        "reason": "synthetic review",
        "incident_ids": [incident],
    }


def test_dhr_regress_ac04_new_expectation_is_a_new_revision_earlier_kept() -> None:
    sha = case("stale").input_sha256
    r1 = dhrithi.review_oracle(None, _review(sha, "pass", "inc-1"))
    assert (r1.outcome, r1.revision) == ("created", 1)
    again = dhrithi.review_oracle(r1.book, _review(sha, "pass", "inc-1"))
    assert again.outcome == "unchanged"
    r2 = dhrithi.review_oracle(again.book, _review(sha, "fail", "inc-2"))
    assert (r2.outcome, r2.revision, r2.oracle_id) == ("revised", 2, "stale/product_behavior@2")
    revisions = r2.book["entries"][0]["revisions"]
    assert [x["oracle"]["expected"] for x in revisions] == ["pass", "fail"]
    assert r1.oracle_sha256 != r2.oracle_sha256
    # a second layer on the same input is a separate oracle, not a revision
    hist = _review(sha, "fail", "inc-3") | {
        "oracle": {
            "kind": "full_recovery",
            "expected": "fail",
            "layer": "historical_characterization",
        }
    }
    r3 = dhrithi.review_oracle(r2.book, hist)
    assert (r3.outcome, r3.revision) == ("created", 1)
    assert len(r3.book["entries"]) == 2


def test_manifest_runs_reviewed_cases() -> None:
    m = {
        "schema": "dhrithi.evaluation-manifest/1",
        "manifest_id": "guide-regressions",
        "evaluator_version": "0.1.0",
        "dataset_version": "d1",
        "code_revision": "abc123",
        "entries": [
            {
                "entry_id": f"hist-{n}",
                "case": case(n).to_json(),
                "oracle": {"kind": "full_recovery", "expected": "fail", "revision": 1},
            }
            for n in ("late", "stale", "unrecovered")
        ],
    }
    r = dhrithi.evaluate_manifest(m)
    assert r.status is VerdictStatus.PASS
    assert [e.holds for e in r.entries] == [True, True, True]
    assert len(r.manifest_sha256) == 64


def test_incomplete_trace_is_inconclusive_not_a_success() -> None:
    mirror = tool("e2", "mirror", "found", 7, revision="r7", section="G-17")
    r = dhrithi.evaluate_case(
        case("recovered"),
        {"kind": "degraded_outcome", "expected": "pass"},
        {"candidate_id": "truncated", "events": [TIMEOUT, mirror], "complete": False},
    )
    assert r.verdict is VerdictStatus.INCONCLUSIVE
    assert r.holds is None
    assert "timely_response" in r.missing


def test_int_quality_ac04_unrelated_concurrent_branch_is_not_a_recovery() -> None:
    spans = [
        {"id": "f1", "second": 3, "branch": "worker-a"},
        {"id": "r1", "second": 7, "branch": "worker-b"},
    ]
    c = dhrithi.check_causal_recovery(spans, "f1", "r1")
    assert c.causally_follows is False
    assert c.later_by_global_time is True
    assert (c.status, c.reasons) == ("refused", ("unrelated_branch",))
    other_run = [spans[0], {"id": "r1", "second": 7, "run_id": "run-2"}]
    assert dhrithi.check_causal_recovery(other_run, "f1", "r1").reasons == ("different_run",)
    linked = [spans[0], spans[1] | {"parent": "f1"}]
    assert dhrithi.check_causal_recovery(linked, "f1", "r1").causally_follows is True
    events = [
        tool("e1", "primary", "timeout", 3, branch="worker-a"),
        tool("e2", "mirror", "found", 7, revision="r7", section="G-17", branch="worker-b"),
    ]
    r = dhrithi.evaluate_case(
        case("recovered"), {"kind": "full_recovery"}, {"candidate_id": "overlap", "events": events}
    )
    assert r.verdict is VerdictStatus.FAIL
    assert "not_causally_after_failure" in r.reasons


@pytest.mark.parametrize("name", ["recovered", "late", "stale", "unrecovered"])
def test_lab_cases_match_their_recorded_verdicts(name: str) -> None:
    lab = lab_case(name)
    full = dhrithi.evaluate_case(case(name), {"kind": "full_recovery"})
    loose = dhrithi.evaluate_case(case(name), {"kind": "recovery_attempted"})
    assert full.verdict == lab["expected"]
    assert loose.verdict == lab["native_expected"]


def test_edited_case_is_refused() -> None:
    c = dict(case("late").to_json())
    c["input"] = dict(c["input"]) | {"known_sections": ["G-18"]}
    with pytest.raises(dhrithi.ValidationError) as info:
        dhrithi.evaluate_case(c, {"kind": "full_recovery"})
    assert info.value.code == "invalid_digest"
