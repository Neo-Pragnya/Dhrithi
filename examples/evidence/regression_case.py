"""Regression cases: sanitize an incident, grade it under two oracles, test a fix, and keep reviewed expectations.

Reads data/regression-candidate.json: a synthetic incident in which the primary retriever timed out at 3 s and a
mirror answered at 48 s, after the 45 s deadline. The raw record also carries a prompt and operator notes, which
must never be copied into a test case.
"""

import json
from pathlib import Path

import dhrithi

candidate = json.loads(Path("data/regression-candidate.json").read_text(encoding="utf-8"))

# 1. Sanitize: only allow-listed fields are copied; the rest are listed by path, never by value.
case = dhrithi.sanitize_candidate(candidate)
print("case:", case.case_id, "| input_sha256 starts", case.input_sha256[:12])
print("dropped_fields:", list(case.dropped_fields))
prompt = candidate["raw"]["prompt"]
print("prompt text copied anywhere:", prompt in json.dumps(case.to_json()))
print(
    "lineage:",
    json.dumps(case.to_json()["lineage"]["incident_ids"]),
    case.to_json()["lineage"]["release_id"],
)
print()

# 2. Grade the historical trace under a strict oracle and a loose one.
strict = dhrithi.evaluate_case(case, {"kind": "full_recovery", "expected": "fail"})
print(
    "full_recovery:",
    strict.verdict,
    "| holds",
    strict.holds,
    "| checks",
    dict(sorted(strict.checks.items())),
)
print("  reasons:", list(strict.reasons))
loose = dhrithi.evaluate_case(case, {"kind": "recovery_attempted", "expected": "pass"})
print("recovery_attempted:", loose.verdict, "| holds", loose.holds, "| checks", dict(loose.checks))
print()

# 3. Test a fixed product against the same case: its own events replace the historical ones.
fixed = {
    "candidate_id": "late-fix",
    "events": [
        {"id": "e1", "kind": "tool", "tool": "primary", "result": "timeout", "second": 3},
        {
            "id": "e2",
            "kind": "tool",
            "tool": "mirror",
            "result": "found",
            "second": 9,
            "revision": "r7",
            "section": "G-17",
        },
    ],
}
new = dhrithi.evaluate_case(
    case,
    {"kind": "full_recovery", "expected": "pass", "layer": "product_behavior"},
    candidate=fixed,
)
print("fixed product, full_recovery:", new.verdict, "| holds", new.holds)
print()

# 4. Reviewed expectations live in an oracle book, one entry per input digest and layer.
review = {
    "schema": "dhrithi.oracle-review/1",
    "case_id": case.case_id,
    "input_sha256": case.input_sha256,
    "oracle": {"kind": "full_recovery", "expected": "fail", "layer": "historical_characterization"},
    "reviewer": "requirement-owner",
    "reason": "the late mirror must stay a detected fault",
    "incident_ids": ["inc-41"],
}
r1 = dhrithi.review_oracle(None, review)
print("review 1:", r1.outcome, r1.oracle_id)
r2 = dhrithi.review_oracle(r1.book, dict(review, incident_ids=["inc-41", "inc-57"]))
print("review 2 (another incident):", r2.outcome, r2.oracle_id)
product = dict(
    review,
    oracle={"kind": "full_recovery", "expected": "pass", "layer": "product_behavior"},
    reason="the fixed product answers by the deadline",
    incident_ids=["inc-57"],
)
r3 = dhrithi.review_oracle(r2.book, product)
print("review 3 (product layer):", r3.outcome, r3.oracle_id)
degraded = dict(
    product,
    oracle={"kind": "degraded_outcome", "expected": "pass", "layer": "product_behavior"},
    reason="a partial answer by the deadline is acceptable",
)
r4 = dhrithi.review_oracle(r3.book, degraded)
print("review 4 (new expectation):", r4.outcome, r4.oracle_id)
for entry in r4.book["entries"]:
    print(
        "book entry:", entry["layer"], "revisions", [rev["revision"] for rev in entry["revisions"]]
    )
