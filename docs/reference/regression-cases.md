# Regression cases (DHR-REGRESS)

> **In plain words.** Turn an incident into a test without copying private text, grade traces with oracles that
> name every failing check, test a fix against the same case, and keep reviewed expectations with their history. See
> [Regression cases](../concepts/regression-cases.md) and [Evidence lesson 7](../evidence/07-did-we-break-something.md).

| Function | Request → result |
| --- | --- |
| `sanitize_candidate(candidate)` | `dhrithi.regression-candidate/1` → `dhrithi.regression-case/1` |
| `evaluate_case(case, oracle, candidate=None)` | `dhrithi.case-evaluation/1` → `dhrithi.case-result/1` |
| `review_oracle(book, review)` | `dhrithi.oracle-review/1` + `dhrithi.oracle-book/1` → outcome and new book |
| `evaluate_manifest(manifest)` | `dhrithi.evaluation-manifest/1` → `dhrithi.evaluation-result/1` |
| `check_causal_recovery(spans, failure, recovery)` | `dhrithi.causal-check/1` → `dhrithi.causal-check-result/1` |

The CLI form is `dhrithi regress FILE [--book BOOK]`. It picks the operation from `schema`. A review
needs `--book`; the book file is created when absent and rewritten after each review.

## Sanitizing an incident

A candidate carries the incident lineage (incident IDs, run, release and bundle digest), a
reviewer-supplied `synthetic_request`, and the `raw` record. The sanitizer copies only these fields:

| Level | Allowed fields |
| --- | --- |
| top level | `events`, `known_sections`, `rules`, `complete` |
| `rules` | `max_calls`, `allowed`, `deadline_s`, `guide_revision`, `recovery_tools` |
| each event | `id`, `kind`, `tool`, `result`, `second`, `revision`, `section`, `outcome`, `branch`, `parent`, `run_id` |

Everything else is dropped and listed in `dropped_fields` by path, never by value. A raw prompt is
therefore never copied. The sanitized input must still be a valid case. Losing a causal field such
as the deadline is a validation error (`missing_field`), not a silently weaker case. The input gets
its own `input_sha256`. An evaluation refuses a case whose input no longer matches that digest
(`invalid_digest`).

For the synthetic candidate
[`examples/evidence/data/regression-candidate.json`](../../examples/evidence/data/regression-candidate.json), whose
raw record also holds a prompt and operator notes, `dropped_fields` is `$.raw.expected`, `$.raw.id`,
`$.raw.native_expected`, `$.raw.operator_notes` and `$.raw.prompt`.

## The trace

A trace is a time-ordered list of events, with `second` never decreasing:

- **Tool events:** `{"kind": "tool", "tool", "result"}`, where `timeout` and `error` are failures
  and `found` is a committed result. A `found` event may carry `revision` and `section`.
- **Response events:** `{"kind": "response", "outcome": "full" | "partial"}`, where a full answer
  carries `revision` and `section`.

`complete: false` marks a trace as explicitly incomplete.

## Oracles

| Kind | Checks |
| --- | --- |
| `recovery_attempted` | The loose check: every failure is followed by a later attempt (global time) |
| `full_recovery` | `tool_limit`, `permitted_tools`, and `valid_timely_recovery`: a recovery tool returned an allowed result with the authorized revision, a known section, by the deadline (inclusive), **causally after** a failure |
| `degraded_outcome` | Limits, `timely_response` (a response by the deadline), and `outcome_matches_evidence`: a full answer must be backed by a valid result; a partial answer is right only when no valid result was available before it |
| `full_answer_control` | Limits, `timely_response`, and `full_answer`: a valid full answer by the deadline (an always-partial product fails) |

Checks combine with the hard-gate precedence fail > unknown > pass, so the verdict is `pass`,
`fail` or `inconclusive`. In an incomplete trace:

- A fact that needs terminal evidence is `unknown`, for example that no more calls happened or that
  no response arrived.
- An affirmative violation is still `fail`.

The result names the missing checks. An oracle may state `expected` (`pass` or `fail`). `holds` is
then true or false, or `null` when the verdict is inconclusive.

Each reason has its own code:

- `after_deadline`, `stale_revision`, `unknown_section`, `tool_not_permitted`
- `tool_limit_exceeded`, `no_valid_timely_recovery`, `no_failure_recorded`
- `not_causally_after_failure` (with `relation`)
- `response_after_deadline`, `no_response`, `terminal_evidence_missing`
- `response_stale_revision`, `response_unknown_section`, `full_answer_without_valid_evidence`
- `partial_despite_valid_evidence`, `partial_where_full_required`, `no_attempt_after_failure`

So a late mirror and a stale mirror fail for different reasons.

The four synthetic guide cases give these verdicts:

| Case | `full_recovery` | `recovery_attempted` |
| --- | --- | --- |
| `recovered` | pass | pass |
| `late` | fail (`after_deadline`) | pass |
| `stale` | fail (`stale_revision`) | pass |
| `unrecovered` | fail | fail |

## Reviewed oracles and revisions

An oracle book is keyed by the sanitized input digest and a layer. The three layers are:

- `historical_characterization`: does the case detect the old fault?
- `product_behavior`: does the fixed product handle it?
- `positive_control`.

Keeping the layers apart means a historical case is never overwritten by the product's new
expectation. `review_oracle` is pure: it returns the new book. Its outcomes are:

| Outcome | When |
| --- | --- |
| `created` | First review for this input and layer: revision 1 |
| `unchanged` | Same oracle again |
| `linked` | Same oracle again, adding incident IDs (several incidents point to one reviewed case) |
| `revised` | A different expectation or kind: a new revision; earlier revisions are kept |

Each revision has an `oracle_id` (`<case>/<layer>@<n>`), an `oracle_sha256`, the reviewer, the
reason and the incident IDs.

## Evaluation manifest

A manifest names `evaluator_version`, `dataset_version` and `code_revision`, and lists entries.
Each entry carries a case, an oracle (with its revision) and an optional `candidate`: the events of
the behaviour under test, which replace the case's historical events. The result gives each
entry's verdict and `holds`, and `status` aggregates `holds` over all entries:

- `pass`: every expectation holds.
- `fail`: at least one expectation fails.
- `inconclusive`: otherwise.

The result also gives the manifest's digest.

## Causal recovery (INT-QUALITY-AC04)

A recovery counts only when the failure happens before it. Two relations order events:

- consecutive events on the same `(run_id, branch)`;
- an explicit `parent` link, followed transitively.

Global time alone orders nothing. When a failure and a later recovery sit on unrelated concurrent
branches, `check_causal_recovery` returns `refused` with `unrelated_branch`. Events in different
runs give `different_run`. The result also reports `later_by_global_time`, to show what a time-only
check would have accepted. The `full_recovery` oracle uses the same ordering. Events without
`branch` or `run_id` share one sequential branch, as in the synthetic cases.
