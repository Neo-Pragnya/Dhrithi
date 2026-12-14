---
title: "Regression cases"
description: "How an incident becomes a test without copying private text: sanitizing with an allow-list, lineage, oracles with checks and reasons, the oracle book with layers and revisions, and causal recovery."
---

# Regression cases

This page explains the design of regression cases. The hands-on version is
[Evidence lesson 7](../evidence/07-did-we-break-something.md); the exact rules are in the
[reference](../reference/regression-cases.md).

## The problem

The best tests come from real incidents: they show what actually went wrong. But an incident record holds things a
test suite must not: the user's prompt, operators' notes, internal IDs. And once a fix lands, the team needs two
different answers from the same incident: "would we still catch the old fault?" and "does the new product handle
it?". If both live in one expectation, fixing the product overwrites the evidence that the fault existed.

## From incident to case

```mermaid
flowchart LR
    I[incident record<br/>lineage + raw] -->|sanitize_candidate| C[regression case<br/>allow-listed input,<br/>dropped_fields, input_sha256]
    C -->|evaluate_case + oracle| V[verdict, checks, reasons, holds]
    C -->|candidate events| V
    V -->|review_oracle| B[oracle book<br/>per input and layer,<br/>numbered revisions]
```

**Sanitizing uses an allow-list, not a deny-list.** A deny-list ("remove the prompt") fails open: the next new
field with private text slips through. The sanitizer copies only named fields (the events, known sections, rules
and the completeness flag) and lists everything else in `dropped_fields` by path, never by value. If dropping a field
removes something the case needs, such as the deadline, sanitizing fails with `missing_field` instead of producing a
weaker test.

**Lineage** keeps where the case came from: incident IDs, run, release and bundle digest. A reviewer adds a
`synthetic_request` in place of the real prompt.

**The input digest.** The sanitized input gets an `input_sha256`. Evaluations refuse a case whose input no longer
matches it (`invalid_digest`), and the oracle book is keyed by it, so an expectation always refers to one exact
input.

## Oracles: checks, reasons, verdicts

An **oracle** grades a trace. Each kind runs a fixed set of named checks, and each failing check gives its own reason
code, so a late mirror (`after_deadline`) and a stale mirror (`stale_revision`) fail differently.

| Kind | In one sentence |
| --- | --- |
| `recovery_attempted` | Every failure was followed by another attempt. |
| `full_recovery` | A permitted recovery tool returned a valid result from the authorized revision, by the deadline, causally after a failure. |
| `degraded_outcome` | A response came by the deadline, and a full answer was backed by evidence while a partial one was given only when no valid evidence existed. |
| `full_answer_control` | A valid full answer came by the deadline. |

Checks combine as **fail > unknown > pass** into `fail`, `inconclusive` or `pass`. A trace marked incomplete cannot
prove a negative ("no response came"), so such checks are unknown; but an actual violation in it is still `fail`.

An oracle may state what it **expects**. `holds` compares: true when the verdict matches, false when not, `null` when
inconclusive. A case that exists to detect an old fault *expects* `fail` on the old trace, and holding means it still
does.

## Testing a fix

A **candidate** is the event list of the behaviour under test. Passed to `evaluate_case`, it replaces the case's
historical events, while the rules, deadline and known sections stay those of the case. The same case thus grades
the old trace and the new product by the same standard. An **evaluation manifest** runs many cases, oracles and
candidates at once, names the evaluator, dataset and code revision, and aggregates `holds` into `pass`, `fail` or
`inconclusive`.

## The oracle book: layers and revisions

The book keeps reviewed expectations, one entry per input digest and **layer**:

| Layer | Asks |
| --- | --- |
| `historical_characterization` | Does the case detect the old fault? |
| `product_behavior` | Does the fixed product handle it? |
| `positive_control` | Does known-good behaviour pass? |

Because the layers are separate, the product's new expectation never overwrites the historical one. Within an
entry, a different expectation is a new **revision**; earlier revisions are kept, each with its `oracle_id`
(`<case>/<layer>@<n>`), `oracle_sha256`, reviewer, reason and incident IDs. A review that adds incident IDs to the
same oracle is `linked`, so several incidents can point at one reviewed case. `review_oracle` is pure: it returns a
new book and changes nothing in place.

## Causal recovery

"The mirror answered after the primary failed" sounds like a time comparison, but across concurrent branches time
orders nothing: a recovery on an unrelated branch did not respond to the failure. Dhrithi orders events only by
consecutive events on the same `(run_id, branch)` and by explicit `parent` links, followed transitively.
`check_causal_recovery` refuses an unrelated branch (`unrelated_branch`) or another run (`different_run`), and also
reports what a time-only check would have accepted. `full_recovery` uses the same ordering.

## Read next

- [Evidence lesson 7](../evidence/07-did-we-break-something.md)
- [Regression cases reference](../reference/regression-cases.md)
