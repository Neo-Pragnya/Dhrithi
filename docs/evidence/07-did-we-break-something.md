---
title: "Evidence 7. Did we break something that worked?"
description: "Turn an incident into a regression case without copying private text, grade it with a strict and a loose oracle, test a fix against it, and keep reviewed expectations in an oracle book with revisions."
---

# Evidence 7. Did we break something that worked?

An incident happened: the guide agent's main retriever timed out, it tried a mirror, and the mirror answered, but
too late. You fixed it. Now you want two things: a test that would have caught the old behaviour, and a test that
the fixed product passes. And you want both without copying the user's prompt or your operators' notes into a test
suite that many people read.

A **regression case** is that test. Dhrithi builds it from the incident record, keeps where it came from, and grades
traces against reviewed expectations called **oracles**. Time: about 20 minutes.

## The words on this page

| Word | Meaning |
| --- | --- |
| **candidate** | The incident record you start from: lineage, a reviewer-written synthetic request, and the `raw` record. |
| **sanitize** | Copy only allow-listed fields into the case; list everything else by path, never by value. |
| **lineage** | Where the case came from: incident IDs, run, release, bundle digest. |
| **trace** | The time-ordered events of one run: tool calls with results, and responses. |
| **oracle** | A rule that grades a trace: `pass`, `fail` or `inconclusive`, with the checks and reasons behind it. |
| **expected** | What the oracle should give for this case. `holds` says whether it did. |
| **oracle book** | Reviewed oracles, one entry per case input and **layer**, each with numbered **revisions**. |

## In one picture

![The late incident on a time axis: the primary retriever times out at 3 seconds, the mirror answers at 48 seconds, after the 45 second deadline. Under full_recovery it fails with after_deadline; under recovery_attempted it passes. A fixed product whose mirror answers at 9 seconds passes full_recovery. The oracle book keeps a historical_characterization entry at revision 1 and a product_behavior entry at revisions 1 and 2](../assets/figures/ev-regression-oracle.svg)

## Run it

[`examples/evidence/regression_case.py`](../../examples/evidence/regression_case.py) reads
[`data/regression-candidate.json`](../../examples/evidence/data/regression-candidate.json), a synthetic incident whose
`raw` record also carries a prompt and operator notes.

<!-- example: evidence/regression_case.py -->
```python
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
```

<!-- expected: evidence/regression_case.py -->
```text
case: late | input_sha256 starts f74e498284c5
dropped_fields: ['$.raw.expected', '$.raw.id', '$.raw.native_expected', '$.raw.operator_notes', '$.raw.prompt']
prompt text copied anywhere: False
lineage: ["inc-41"] guide-r7

full_recovery: fail | holds True | checks {'permitted_tools': 'pass', 'tool_limit': 'pass', 'valid_timely_recovery': 'fail'}
  reasons: ['after_deadline', 'no_valid_timely_recovery']
recovery_attempted: pass | holds True | checks {'attempt_after_failure': 'pass'}

fixed product, full_recovery: pass | holds True

review 1: created late/historical_characterization@1
review 2 (another incident): linked late/historical_characterization@1
review 3 (product layer): created late/product_behavior@1
review 4 (new expectation): revised late/product_behavior@2
book entry: historical_characterization revisions [1]
book entry: product_behavior revisions [1, 2]
```

## Step 1. Sanitize

`sanitize_candidate` copies only these fields:

| Level | Copied |
| --- | --- |
| top level | `events`, `known_sections`, `rules`, `complete` |
| `rules` | `max_calls`, `allowed`, `deadline_s`, `guide_revision`, `recovery_tools` |
| each event | `id`, `kind`, `tool`, `result`, `second`, `revision`, `section`, `outcome`, `branch`, `parent`, `run_id` |

Everything else is dropped and listed in `dropped_fields` by its path. In the output, five fields were dropped,
among them `$.raw.prompt` and `$.raw.operator_notes`, and the check `prompt text copied anywhere: False` confirms the
prompt's words appear nowhere in the case. The case gets an `input_sha256` over its sanitized input; an evaluation
later refuses a case whose input no longer matches it (`invalid_digest`). The lineage, `["inc-41"]` and release
`guide-r7`, travels with the case.

If sanitizing removed something the case needs, such as the deadline, the result is a `missing_field` error, not a
weaker test.

## Step 2. Grade the old trace with two oracles

| Oracle | Asks | Checks | Late case |
| --- | --- | --- | --- |
| `full_recovery` | Did a recovery tool return a valid result, from the authorized revision, by the deadline, after a failure? | `tool_limit`, `permitted_tools`, `valid_timely_recovery` | `fail`: `after_deadline`, `no_valid_timely_recovery` |
| `recovery_attempted` | Was every failure followed by another attempt? | `attempt_after_failure` | `pass` |

The loose oracle passes the incident: it did try again. The strict one fails it, for the exact reason: the mirror
answered after the deadline. Both oracles stated what they `expected` (`fail` and `pass`), so `holds True` for both:
the case behaves as the reviewers said it should. A case that is meant to *detect* the old fault is right when it
fails the old trace.

A verdict combines its checks by **fail > unknown > pass**: any failing check makes the verdict `fail`; otherwise
any unknown check makes it `inconclusive`. In a trace marked `complete: false`, facts that need the end of the run
(such as "no response arrived") are unknown, but an actual violation is still `fail`.

## Step 3. Test the fix

`evaluate_case(case, oracle, candidate=fixed)` grades the fixed product's own events against the same case. In the
example the mirror now answers at second 9, from revision `r7` and section `G-17`, so `full_recovery` gives `pass`
and the oracle, which expected `pass` at the `product_behavior` layer, `holds`.

## Step 4. Keep the reviewed expectations

The oracle book records who decided what, and why, per case input and layer. There are three layers:

| Layer | Asks |
| --- | --- |
| `historical_characterization` | Does the case still detect the old fault? |
| `product_behavior` | Does the fixed product handle it? |
| `positive_control` | Does a known-good behaviour pass? |

Keeping them apart means the product's new expectation (`pass`) never overwrites the historical one (`fail`). The
four reviews in the example:

| Review | Outcome | Why |
| --- | --- | --- |
| 1 | `created` `late/historical_characterization@1` | First review for this input and layer. |
| 2 | `linked` `@1` | The same oracle, now also pointing at incident `inc-57`. Several incidents can share one case. |
| 3 | `created` `late/product_behavior@1` | A different layer gets its own entry. |
| 4 | `revised` `late/product_behavior@2` | A different expectation (`degraded_outcome`) for the same layer: revision 2. Revision 1 is kept. |

A fifth outcome, `unchanged`, is the same oracle again with nothing new. `review_oracle` never edits a book in place:
it returns a new book. Each revision keeps an `oracle_id` (`<case>/<layer>@<n>`), an `oracle_sha256`, the reviewer,
the reason and the incident IDs.

## On the command line

`dhrithi regress FILE` picks the operation from the file's `schema`. Sanitizing the candidate:

<!-- console: evidence -->
```console
$ dhrithi regress data/regression-candidate.json | grep -A6 '"dropped_fields"'
  "dropped_fields": [
    "$.raw.expected",
    "$.raw.id",
    "$.raw.native_expected",
    "$.raw.operator_notes",
    "$.raw.prompt"
  ],
```

A review also needs `--book BOOK`; the book file is created when absent and rewritten after each review.

## Common mistakes

- **Pasting the incident into a test by hand.** That copies whatever private text it held. Sanitize, and give the
  case a reviewer-written `synthetic_request` instead.
- **One layer for everything.** When the fix lands, the historical expectation would be overwritten, and the case
  would stop detecting the old fault.
- **Accepting "it tried again" as recovery.** The loose oracle passes the late mirror. Use `full_recovery` when the
  deadline and the revision matter.

## What you learned

- Sanitizing copies an allow-list and names what it dropped, so private text never enters a case.
- Oracles grade a trace with checks and reasons; `holds` compares the verdict with the reviewed expectation.
- An oracle book keeps layers apart and keeps every revision.

**Next:** [8. A folder you can hand to an auditor](08-a-folder-for-an-auditor.md). The design is in
[Regression cases](../concepts/regression-cases.md) and the exact rules in the
[reference](../reference/regression-cases.md).
