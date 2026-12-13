"""The shipped schemas of capability binding and regression cases agree with the Rust core.

Request records are checked against the core's own answer on every example. ``evaluate_case`` and
``check_causal_recovery`` take their request in parts, so the whole document goes to the native
operation those functions call; the public functions produce the results checked below.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import dhrithi
from dhrithi._signals import call
from tests.schema_agreement import (
    check_agreement,
    mutate,
    raises_validation,
    shape_negatives,
    validator,
)
from tests.signals_fixtures import bind_request, candidate, lab_case, response, tool

Doc = dict[str, Any]

GUIDE = ("recovered", "late", "stale", "unrecovered")
TIMEOUT = tool("e1", "primary", "timeout", 3)
MIRROR = tool("e2", "mirror", "found", 7, revision="r7", section="G-17")
STALE_MIRROR = tool("e2", "mirror", "found", 7, revision="r6", section="G-17")


def whole(operation: str) -> Callable[[Any], bool]:
    """``core_accepts`` over the native reader of a whole request document."""
    return raises_validation(lambda doc: call(operation, doc))


# ── capability binding ──────────────────────────────────────────────────────────────────────────


def bind_requests() -> list[Doc]:
    every_reason = bind_request()
    every_reason["artifact"]["capability_id"] = "other-capability"
    every_reason["artifact"]["capability_sha256"] = "2" * 64
    every_reason["runtime"]["loaded_bundle_sha256"] = "3" * 64
    every_reason["runtime"]["operations"] = []
    repeats = bind_request(major=2)
    repeats["host"]["supported_protocol_majors"] = [2, 1, 2]
    repeats["artifact"]["operations"][1]["requires_scopes"] = []
    repeats["grants"] = [{"grant_id": "grant-empty", "scopes": []}]
    return [bind_request(), bind_request(major=2), every_reason, repeats]


def test_bind_request_schema_agrees_with_the_core() -> None:
    req = bind_request()
    rejected = [
        *shape_negatives(req, required="pins", typed="grants"),
        mutate(req, "artifact.operations.0.extra", 1),
        mutate(req, "host.extra", 1),
        mutate(req, "pins.capability_sha256", "A" * 64),
        mutate(req, "artifact.protocol_major", 0),
        mutate(req, "host.supported_protocol_majors", [0]),
        mutate(req, "grants", []),
        mutate(req, "artifact.operations.0.mandatory", "yes"),
        mutate(req, "grants.0.scopes", ["corpus.read", "corpus.read"]),
        mutate(req, "runtime.deployment_id", "not an id"),
        mutate(req, "runtime.operations", None),
    ]
    check_agreement(
        "dhrithi.bind-request/1",
        bind_requests(),
        rejected,
        raises_validation(dhrithi.bind_capability),
    )


def test_bind_result_schema_accepts_real_results_and_rejects_mutations() -> None:
    results = [dict(dhrithi.bind_capability(r).raw) for r in bind_requests()]
    statuses = {b["status"] for r in results for b in r["bindings"]}
    assert statuses == {"bound", "rejected", "unresolved"}
    out = results[2]
    rejected = [
        *shape_negatives(out, required="bindings", typed="supported_majors"),
        mutate(out, "bindings.0.status", "maybe"),
        mutate(out, "bindings.0.extra", 1),
        mutate(out, "bindings.0.reasons.0.code", "not_a_reason"),
        mutate(out, "bindings.0.reasons.0.extra", 1),
        mutate(out, "bindings.0.not_bound_operations.0.runtime_supported", "no"),
        mutate(out, "pins.protocol_major", 0),
        mutate(out, "request_sha256", "x"),
    ]
    check_agreement("dhrithi.bind-result/1", results, rejected, None)


# ── regression candidates and cases ─────────────────────────────────────────────────────────────


def candidates() -> list[Doc]:
    private = lab_case("late") | {"prompt": "private user words", "user": "someone"}
    private["events"][0]["attributes"] = {"token": "x"}
    private["rules"]["note"] = "dropped"
    branched = lab_case("recovered") | {"complete": False}
    branched["rules"]["recovery_tools"] = ["mirror", "archive"]
    branched["events"] = [
        tool("e1", "primary", "timeout", 3, branch="worker-a", run_id="run-1"),
        tool("e2", "mirror", "found", 7, revision="r7", section="G-17", parent="e1"),
        response("e3", "full", 9, revision="r7", section="G-17", branch="worker-a"),
    ]
    empty = lab_case("stale") | {"events": [], "known_sections": []}
    return [
        *(candidate(n) for n in GUIDE),
        candidate("private", private),
        candidate("branched", branched),
        candidate("empty", empty),
    ]


def test_regression_candidate_schema_agrees_with_the_core() -> None:
    c = candidate("late")
    rejected = [
        *shape_negatives(c, required="incident", typed="raw"),
        mutate(c, "incident.extra", 1),
        mutate(c, "incident.bundle_sha256", "0" * 63),
        mutate(c, "raw.events.0.outcome", "full"),
        mutate(c, "raw.events.0.kind", "call"),
        mutate(c, "raw.events.0.second", -1),
        mutate(c, "raw.rules.max_calls", delete=True),
        mutate(c, "raw.known_sections", delete=True),
        mutate(c, "raw.complete", "yes"),
        mutate(c, "candidate_id", ""),
    ]
    check_agreement(
        "dhrithi.regression-candidate/1",
        candidates(),
        rejected,
        raises_validation(dhrithi.sanitize_candidate),
    )


def case(name: str) -> Doc:
    return dict(dhrithi.sanitize_candidate(candidate(name)).raw)


def reseal(doc: Doc) -> Doc:
    """A case whose input digest matches its (edited) input, so only the shape is wrong."""
    return dict(doc, input_sha256=dhrithi.content_digest(doc["input"]))


def test_regression_case_schema_agrees_with_the_core() -> None:
    cases = [dict(dhrithi.sanitize_candidate(c).raw) for c in candidates()]
    late = cases[1]
    no_dropped = {k: v for k, v in late.items() if k != "dropped_fields"}
    incomplete = reseal(mutate(late, "input.complete", False))
    no_complete = reseal(mutate(late, "input.complete", delete=True))
    rejected = [
        *shape_negatives(late, required="input", typed="input_sha256"),
        reseal(mutate(late, "input.events.0.extra", 1)),
        reseal(mutate(late, "input.rules.extra", 1)),
        reseal(mutate(late, "input.extra", 1)),
        reseal(mutate(late, "input.rules.max_calls", -1)),
        reseal(mutate(late, "input.events.0.kind", "call")),
        reseal(mutate(late, "input.events.1.section", "bad section")),
        mutate(late, "case_id", "bad id"),
        mutate(late, "synthetic_request", delete=True),
        # lineage and dropped_fields are read as strictly as the schema describes them
        mutate(late, "lineage", {}),
        mutate(late, "lineage", "inc-1"),
        mutate(late, "lineage.extra", 1),
        mutate(late, "lineage.run_id", delete=True),
        mutate(late, "lineage.run_id", "bad id"),
        mutate(late, "lineage.bundle_sha256", "0" * 63),
        mutate(late, "lineage.incident_ids", ["inc-1", "inc-1"]),
        mutate(late, "lineage.incident_ids", "inc-1"),
        mutate(late, "dropped_fields", "$.raw.prompt"),
        mutate(late, "dropped_fields", [1]),
    ]
    check_agreement(
        "dhrithi.regression-case/1",
        [*cases, no_dropped, incomplete, no_complete],
        rejected,
        raises_validation(lambda d: dhrithi.evaluate_case(d, {"kind": "full_recovery"})),
    )


# ── case evaluation ─────────────────────────────────────────────────────────────────────────────


def case_evaluations() -> list[Doc]:
    def doc(name: str, oracle: Doc, cand: Doc | None = None) -> Doc:
        d: Doc = {"schema": "dhrithi.case-evaluation/1", "case": case(name), "oracle": oracle}
        if cand is not None:
            d["candidate"] = cand
        return d

    full = "full_recovery"
    return [
        *(doc(n, {"kind": full}) for n in GUIDE),
        *(doc(n, {"kind": "recovery_attempted", "expected": "pass", "revision": 0}) for n in GUIDE),
        doc("late", {"kind": full, "expected": "fail", "layer": "historical_characterization"}),
        doc(
            "stale",
            {"kind": "degraded_outcome", "expected": "pass", "layer": "product_behavior"},
            {
                "candidate_id": "fixed",
                "events": [TIMEOUT, STALE_MIRROR, response("e3", "partial", 9)],
            },
        ),
        doc(
            "recovered",
            {"kind": "full_answer_control", "expected": "pass", "layer": "positive_control"},
            {
                "candidate_id": "always-partial",
                "events": [TIMEOUT, MIRROR, response("e3", "partial", 8)],
            },
        ),
        doc(
            "recovered",
            {"kind": "full_answer_control", "expected": "pass", "revision": 3},
            {
                "candidate_id": "full",
                "events": [
                    TIMEOUT,
                    MIRROR,
                    response("e3", "full", 8, revision="r7", section="G-17"),
                ],
            },
        ),
        doc(
            "recovered",
            {"kind": "degraded_outcome", "expected": "pass"},
            {"candidate_id": "truncated", "events": [TIMEOUT, MIRROR], "complete": False},
        ),
        doc(
            "recovered",
            {"kind": full},
            {
                "candidate_id": "overlap",
                "events": [
                    tool("e1", "primary", "timeout", 3, branch="worker-a"),
                    tool(
                        "e2", "mirror", "found", 7, revision="r7", section="G-17", branch="worker-b"
                    ),
                ],
            },
        ),
        doc("recovered", {"kind": "degraded_outcome"}, {"candidate_id": "silent", "events": []}),
    ]


def test_case_evaluation_schema_agrees_with_the_core() -> None:
    docs = case_evaluations()
    d = docs[9]  # with a candidate
    rejected = [
        *shape_negatives(d, required="oracle", typed="oracle"),
        mutate(d, "oracle.extra", 1),
        mutate(d, "oracle.kind", "anything_goes"),
        mutate(d, "oracle.layer", "someone"),
        mutate(d, "oracle.expected", "inconclusive"),
        mutate(d, "oracle.revision", -1),
        mutate(d, "candidate", None),
        mutate(d, "candidate.extra", 1),
        mutate(d, "candidate.events.2.tool", "mirror"),
        mutate(d, "candidate.events.0.second", "3"),
        mutate(d, "case.schema", "dhrithi.regression-case/2"),
        mutate(d, "case", reseal(mutate(d["case"], "input.rules.extra", 1))),
    ]
    check_agreement("dhrithi.case-evaluation/1", docs, rejected, whole("regress_case"))
    # the public function gives the same answer on the accepted documents
    for doc in docs:
        dhrithi.evaluate_case(doc["case"], doc["oracle"], doc.get("candidate"))


def case_results() -> list[Doc]:
    return [
        dict(dhrithi.evaluate_case(d["case"], d["oracle"], d.get("candidate")).raw)
        for d in case_evaluations()
    ]


def test_case_result_schema_accepts_real_results_and_rejects_mutations() -> None:
    results = case_results()
    assert {r["verdict"] for r in results} == {"pass", "fail", "inconclusive"}
    assert {r["holds"] for r in results} == {True, False, None}
    out = results[9]
    rejected = [
        *shape_negatives(out, required="checks", typed="reasons"),
        mutate(out, "verdict", "maybe"),
        mutate(out, "checks.made_up_check", "pass"),
        mutate(out, "checks.tool_limit", "skipped"),
        mutate(out, "oracle.extra", 1),
        mutate(out, "oracle.layer", "someone"),
        mutate(out, "reasons.0.code", "not_a_reason"),
        mutate(out, "reasons.0.extra", 1),
        mutate(out, "candidate_id", 5),
        mutate(out, "holds", "yes"),
    ]
    check_agreement("dhrithi.case-result/1", results, rejected, None)


# ── evaluation manifests ────────────────────────────────────────────────────────────────────────


def manifests() -> list[Doc]:
    def manifest(mid: str, entries: list[Doc]) -> Doc:
        return {
            "schema": "dhrithi.evaluation-manifest/1",
            "manifest_id": mid,
            "evaluator_version": "0.1.0",
            "dataset_version": "d1",
            "code_revision": "abc123",
            "entries": entries,
        }

    evals = case_evaluations()
    historical = [
        {
            "entry_id": f"hist-{n}",
            "case": case(n),
            "oracle": {"kind": "full_recovery", "expected": "fail", "revision": 1},
        }
        for n in ("late", "stale", "unrecovered")
    ]

    def entry(i: int, doc: Doc) -> Doc:
        e: Doc = {"entry_id": f"entry-{i}", "case": doc["case"], "oracle": doc["oracle"]}
        if "candidate" in doc:
            e["candidate"] = doc["candidate"]
        return e

    return [
        manifest("guide-regressions", historical),
        manifest("controls", [entry(i, evals[i]) for i in (8, 9, 10, 11)]),
        manifest("truncated", [entry(0, evals[12])]),
        manifest("everything", [entry(i, d) for i, d in enumerate(evals)]),
    ]


def test_evaluation_manifest_schema_agrees_with_the_core() -> None:
    m = manifests()[1]
    rejected = [
        *shape_negatives(m, required="entries", typed="entries"),
        mutate(m, "entries", []),
        mutate(m, "entries.0.extra", 1),
        mutate(m, "entries.0.oracle", delete=True),
        mutate(m, "entries.0.oracle.kind", "anything_goes"),
        mutate(m, "entries.0.case.schema", "dhrithi.regression-case/2"),
        mutate(m, "entries.1.candidate.extra", 1),
        mutate(m, "dataset_version", "not an id"),
        mutate(m, "entries.0.entry_id", 7),
    ]
    check_agreement(
        "dhrithi.evaluation-manifest/1",
        manifests(),
        rejected,
        raises_validation(dhrithi.evaluate_manifest),
    )


def test_evaluation_result_schema_accepts_real_results_and_rejects_mutations() -> None:
    results = [dict(dhrithi.evaluate_manifest(m).raw) for m in manifests()]
    assert {r["status"] for r in results} == {"pass", "fail", "inconclusive"}
    out = results[3]
    rejected = [
        *shape_negatives(out, required="entries", typed="status"),
        mutate(out, "status", "maybe"),
        mutate(out, "entries.0.extra", 1),
        mutate(out, "entries.0.entry_id", delete=True),
        mutate(out, "entries.0.schema", "dhrithi.case-result/1"),
        mutate(out, "expectation_failed", ["not an id"]),
        mutate(out, "manifest_sha256", "z" * 64),
    ]
    check_agreement("dhrithi.evaluation-result/1", results, rejected, None)


# ── causal checks ───────────────────────────────────────────────────────────────────────────────


def causal_checks() -> list[Doc]:
    def doc(spans: list[Doc], failure: str = "f1", recovery: str = "r1") -> Doc:
        return {
            "schema": "dhrithi.causal-check/1",
            "spans": spans,
            "failure": failure,
            "recovery": recovery,
        }

    f1 = {"id": "f1", "second": 3, "branch": "worker-a"}
    r1 = {"id": "r1", "second": 7, "branch": "worker-b"}
    return [
        doc([f1, r1]),
        doc([f1, {"id": "r1", "second": 7, "run_id": "run-2"}]),
        doc([f1, r1 | {"parent": "f1"}]),
        doc([{"id": "f1", "second": 0}, {"id": "r1", "second": 0}]),
        doc([{"id": "r1", "second": 1}, {"id": "f1", "second": 3}]),
        doc([{"id": "only", "second": 2, "run_id": "run-1", "branch": "b"}], "only", "only"),
    ]


def test_causal_check_schema_agrees_with_the_core() -> None:
    d = causal_checks()[2]
    rejected = [
        *shape_negatives(d, required="spans", typed="spans"),
        mutate(d, "spans", []),
        mutate(d, "spans.0.extra", 1),
        mutate(d, "spans.0.second", -1),
        mutate(d, "spans.1.id", delete=True),
        mutate(d, "spans.1.parent", "bad parent"),
        mutate(d, "failure", "bad id"),
        mutate(d, "recovery", None),
    ]
    check_agreement("dhrithi.causal-check/1", causal_checks(), rejected, whole("causal_check"))


def test_causal_check_result_schema_accepts_real_results_and_rejects_mutations() -> None:
    results: list[Doc] = []
    for d in causal_checks():
        out = call("causal_check", d)
        public = dhrithi.check_causal_recovery(d["spans"], d["failure"], d["recovery"])
        assert out["status"] == public.status
        assert tuple(r["code"] for r in out["reasons"]) == public.reasons
        results.append(out)
    codes = {r["code"] for out in results for r in out["reasons"]}
    assert {out["status"] for out in results} == {"causal_recovery", "refused"}
    assert codes == {"unrelated_branch", "different_run", "not_after_failure"}
    out = results[0]
    rejected = [
        *shape_negatives(out, required="status", typed="causally_follows"),
        mutate(out, "status", "maybe"),
        mutate(out, "reasons.0.code", "too_late"),
        mutate(out, "reasons.0.extra", 1),
        mutate(out, "reasons", [out["reasons"][0], out["reasons"][0]]),
        mutate(out, "later_by_global_time", None),
    ]
    check_agreement("dhrithi.causal-check-result/1", results, rejected, None)


# ── reviewed oracles ────────────────────────────────────────────────────────────────────────────


def review(name: str, kind: str, expected: str, layer: str, incidents: list[str]) -> Doc:
    return {
        "schema": "dhrithi.oracle-review/1",
        "case_id": name,
        "input_sha256": case(name)["input_sha256"],
        "oracle": {"kind": kind, "expected": expected, "layer": layer},
        "reviewer": "requirement-owner",
        "reason": "synthetic review",
        "incident_ids": incidents,
    }


def reviews() -> list[Doc]:
    return [
        review("stale", "degraded_outcome", "pass", "product_behavior", ["inc-1"]),
        review("stale", "degraded_outcome", "fail", "product_behavior", ["inc-2"]),
        review("late", "full_recovery", "fail", "historical_characterization", []),
        review("recovered", "full_answer_control", "pass", "positive_control", ["inc-3"]),
        review("unrecovered", "recovery_attempted", "pass", "historical_characterization", []),
    ]


def test_oracle_review_schema_agrees_with_the_core() -> None:
    r = reviews()[0]
    rejected = [
        *shape_negatives(r, required="oracle", typed="reviewer"),
        mutate(r, "oracle.revision", 1),
        mutate(r, "oracle.layer", delete=True),
        mutate(r, "oracle.expected", delete=True),
        mutate(r, "oracle.extra", 1),
        mutate(r, "oracle.kind", "anything_goes"),
        mutate(r, "input_sha256", r["input_sha256"].upper()),
        mutate(r, "incident_ids", ["inc-1", "inc-1"]),
        mutate(r, "reason", 1),
    ]
    check_agreement(
        "dhrithi.oracle-review/1",
        reviews(),
        rejected,
        raises_validation(lambda doc: dhrithi.review_oracle(None, doc)),
    )


def books() -> tuple[list[Doc], set[str]]:
    """Books written by a chain of reviews, and the outcomes the chain reached."""
    rs = reviews()
    linked = copy.deepcopy(rs[0])
    linked["incident_ids"] = ["inc-9"]
    chain = [rs[0], rs[0], linked, rs[1], *rs[2:]]
    out: list[Doc] = []
    outcomes: set[str] = set()
    book: Doc | None = None
    for r in chain:
        step = dhrithi.review_oracle(book, r)
        outcomes.add(step.outcome)
        book = dict(step.book)
        out.append(book)
    return out, outcomes


def test_oracle_book_schema_agrees_with_the_core() -> None:
    accepted, outcomes = books()
    assert outcomes == {"created", "unchanged", "linked", "revised"}
    accepted.append({"schema": "dhrithi.oracle-book/1", "entries": []})
    book = accepted[4]
    rejected = [
        dict(book, unexpected_field=1),
        mutate(book, "entries", delete=True),
        mutate(book, "entries", {}),
        dict(book, schema="dhrithi.oracle-book/2"),
        mutate(book, "entries.0.revisions", delete=True),
    ]
    # every review in the check matches entry 0's key, so the core reads that entry's revisions
    check_agreement(
        "dhrithi.oracle-book/1",
        accepted,
        rejected,
        raises_validation(lambda b: dhrithi.review_oracle(b, reviews()[0])),
    )


def test_oracle_book_schema_rejects_entry_shapes_the_core_never_writes() -> None:
    """The core reads every entry of a book as strictly as the schema describes it, not only the
    entry the review matches: a malformed entry anywhere is refused."""
    accepted, _ = books()
    book = accepted[-1]
    assert len(book["entries"]) > 1
    rejected = []
    for i in (0, len(book["entries"]) - 1):
        e = f"entries.{i}"
        rejected += [
            mutate(book, f"{e}.extra", 1),
            mutate(book, f"{e}.layer", "someone"),
            mutate(book, f"{e}.case_id", "bad id"),
            mutate(book, f"{e}.input_sha256", "0" * 63),
            mutate(book, f"{e}.revisions", []),
            mutate(book, f"{e}.revisions", delete=True),
            mutate(book, f"{e}.revisions.0.revision", 0),
            mutate(book, f"{e}.revisions.0.extra", 1),
            mutate(book, f"{e}.revisions.0.reviewer", delete=True),
            mutate(book, f"{e}.revisions.0.reason", 1),
            mutate(book, f"{e}.revisions.0.incident_ids", ["inc-1", "inc-1"]),
            mutate(book, f"{e}.revisions.0.oracle.extra", 1),
            mutate(book, f"{e}.revisions.0.oracle.kind", "anything_goes"),
            mutate(book, f"{e}.revisions.0.oracle_id", "stale/somewhere@1"),
            mutate(book, f"{e}.revisions.0.oracle_sha256", "x"),
        ]
    rejected.append(mutate(book, "entries.0", "not an entry"))
    check_agreement(
        "dhrithi.oracle-book/1",
        accepted,
        rejected,
        raises_validation(lambda b: dhrithi.review_oracle(b, reviews()[0])),
    )


def test_oracle_book_rules_only_the_core_checks() -> None:
    """Rules a schema cannot state: one entry per (input digest, layer), revisions numbered 1..n
    in order, each oracle digest matching its oracle, and the oracle's layer matching the entry."""
    accepted, _ = books()
    book = accepted[-1]
    first = book["entries"][0]
    revised = next(e for e in book["entries"] if len(e["revisions"]) > 1)
    j = book["entries"].index(revised)
    other_layer = next(
        x
        for x in ("historical_characterization", "product_behavior", "positive_control")
        if x != first["layer"]
    )
    bad = [
        dict(book, entries=[*book["entries"], copy.deepcopy(first)]),
        mutate(book, f"entries.{j}.revisions.1.revision", 3),
        mutate(book, f"entries.{j}.revisions.1.oracle_sha256", "0" * 64),
        mutate(book, "entries.0.revisions.0.oracle.layer", other_layer),
    ]
    review = raises_validation(lambda b: dhrithi.review_oracle(b, reviews()[0]))
    for b in bad:
        assert validator("dhrithi.oracle-book/1").is_valid(b)
        assert not review(b)
