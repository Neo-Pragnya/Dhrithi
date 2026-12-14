---
title: "Decisions and verdicts"
description: "The inclusive admission boundary, decision events that carry their own arithmetic, and hard-gate verdicts where no score can outrank a failure."
---

# Decisions and verdicts

Coverage is about what a runtime claims it will do. This page is about two kinds of answer Dhrithi computes from
numbers and results: **admission** (may this one action go ahead?) and **verdicts** (do these checks, taken
together, pass?). Both are small rules, made exact so that anyone can recompute them from the record alone.
Lesson [7](../learn/07-decisions-and-verdicts.md) is the hands-on version.

![Admission: 2 used plus 1 within a limit of 3 is admitted; 3 used plus 1 is rejected. Verdict: pass, pass, pass gives pass; an unknown gives inconclusive; a fail gives fail](../assets/figures/decision-verdict.svg)

## Admission is inclusive, and says so

The rule is:

> admit exactly when `current + increment <= limit_inclusive`

`current` is what is already used, `increment` what is asked for (at least 1), and the limit is inclusive: "at most
3" admits the third attempt and rejects the fourth. Off-by-one disagreements between a requirement and a runtime
are common, so the inclusiveness is in the field name, and compilation turns "fewer than 3" (`< 3`) into
`limit_inclusive: 2` instead of leaving the comparison to each reader. A bound with no comparison is refused at
compile time (`ambiguous_boundary`).

A rejection is a decision in its own right: it is recorded, and it leaves the used count unchanged
(`used_after` equals `current`). With a limit of 0, nothing is admitted.

The core computes the sum in a wider integer type, so two safe integers can never overflow into a wrong answer. The
test suite also runs the fixtures against a deliberately weakened comparison (`<` instead of `<=`) to prove they
would catch it.

## Decision events carry their own arithmetic

A `dhrithi.decision/1` event records one admission: the numbers (`current`, `requested_increment`,
`limit_inclusive`) and the `action` taken. Validation recomputes the action from the numbers; an event whose action
disagrees is invalid with `action_contradicts_limit`. So a decision record is self-checking: it cannot say
"admitted" for numbers that require a rejection.

A decision also names the bundle, release, subject, deployment and rule it applied. That lets coverage count it as
an **exercised** case of a rule, and lets an import against a bundle check that the event used the bundle's own
limit, operation, scope, unit and point (`bundle_join_failed` otherwise). An evidence manifest can replay the bound
rule and flag a decision whose recorded action differs (`decision_replay_mismatch`).

## Verdicts are hard gates

A verdict combines the results of **mandatory checks**, each `pass`, `fail` or `unknown`:

1. any `fail` → `fail`;
2. otherwise any `unknown` → `inconclusive`;
3. otherwise `pass`.

The verdict lists the checks by ID in `passed`, `failed` and `missing` (the unknown ones), in input order, with
`total`. A bare status string gets the ID `mandatory[i]`.

Two consequences are deliberate:

- **A failure cannot be outvoted.** Ten passes and one fail is a fail.
- **Missing evidence is not a pass.** An `unknown` result makes the verdict `inconclusive`, and the CLI exits with
  status 3, so a pipeline cannot mistake "we could not tell" for "fine".

**Advisory** values (a similarity score, a model's rating) can be passed alongside. They are carried into the
verdict unchanged and never read: a high score cannot outrank a failed hard rule.

The input must be well-formed: an empty list of mandatory checks is refused (`empty_array`), two checks with the
same ID are refused (`duplicate_rule_id`), and a status other than the three is refused (`invalid_value`).

## The release decision stays yours

Dhrithi computes the verdict. Whether to release on `pass`, hold on `inconclusive` or investigate a `fail` is
the consumer's decision; the verdict and the records under it are the evidence for that decision.
