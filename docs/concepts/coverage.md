---
title: "Coverage"
description: "How a receipt is assessed against a bundle: identity before rules, the four assessments, the two ratios, and what the evidence field says each conclusion rests on."
---

# Coverage

Coverage answers one question: **does this runtime claim to enforce every rule of exactly this bundle, the way each
rule requires?** It compares a contract bundle (what is required) with a capability receipt (what a runtime
claims), for a deployment you name. This page explains the order of the assessment, what each result means, and
what coverage deliberately does not conclude. Lesson [6](../learn/06-obligations-and-coverage.md) works through an
example.

![Three rules required by the bundle; the receipt claims export only in observe mode after dispatch, retrieval as required, and search not at all; status insufficient_coverage, preventive 1 of 3, observational 1 of 3](../assets/figures/coverage.svg)

## Order of assessment

1. **Schema major** of the bundle and the receipt. A major this reader does not know gives the status
   `unsupported_major` and no ratios.
2. **Shape.** Both records must be valid. A malformed bundle or receipt is not a coverage result; it raises a
   `ValidationError` (see [validation and reason codes](validation-and-reason-codes.md)).
3. **Identity.** Four values must match:

   | Field | Compared with |
   | --- | --- |
   | `subject` | the bundle's subject |
   | `release_id` | the bundle's release |
   | `bundle_sha256` | the digest of the bundle's canonical bytes |
   | `deployment_id` | the deployment **you** expected, not one the receipt chooses |

   Every field that differs becomes a reason `identity_mismatch` with `expected` and `found`. If there is any, the
   status is `identity_mismatch` and every rule is `not_evaluated`.
4. **Rules.** Each rule of the bundle is looked up in the receipt's `coverage` by `rule_id` and compared on five
   fields: operation, unit, scope, enforcement point and mode. A claim for a `rule_id` the bundle does not have is a
   reason `unknown_rule_claimed`.
5. **Totals.** The two ratios and the status.

Checking identity first is what keeps a receipt for another bundle from being read as "partial coverage" of this
one. The expected deployment is an argument for the same reason: a receipt cannot vouch for where it came from.

## The assessments

| Assessment | When | Mismatches listed |
| --- | --- | --- |
| `supported` | All five fields equal the rule's | none |
| `observe_only` | The claim's mode is `observe`, and only mode and enforcement point differ | mode, and the point if it differs |
| `unsupported` | Any other difference: operation, unit or scope, mode `unsupported`, or `enforce` at another point | every differing field |
| `not_claimed` | No claim with this `rule_id` | none |
| `not_evaluated` | Identity failed | none |

Each mismatch names the `field`, what was `claimed` and what is `required`, so a report tells the runtime's owner
exactly what to change.

A receipt may describe more than a v1 contract can require: scopes such as `worker`, units such as
`completed_calls`, points such as `after_export`. That lets a runtime describe honestly what it does, and coverage
shows precisely where that falls short of the contract.

## The ratios and the status

Both ratios have the same denominator: the bundle's rules that must be enforced.

- `preventive.covered` is the number of `supported` rules: rules the runtime claims to stop before dispatch, as
  required.
- `observational.covered` is the number of `observe_only` rules: rules it claims only to watch.

A ratio is always reported as covered and total, never as a percentage, so "1 of 3" cannot be confused with
"1 of 1".

The status is `supported` only when every rule is `supported` and there is no reason (no unknown rule claimed).
Otherwise, with identity intact, it is `insufficient_coverage`.

## What it rests on: the `evidence` field

A coverage report states its own basis:

| Key | Value | Meaning |
| --- | --- | --- |
| `supported` | `claimed_by_receipt` | Support is the runtime's claim, nothing more |
| `exercised` | `not_assessed`, or `assessed_from_events` | Whether decision events were given and counted |
| `complete` | `not_assessed` | Whether every call went through the check: never assessed by coverage |

With decision events, each rule's `exercised` is the number of events that apply to it: the same deployment,
subject, release and bundle digest, and the rule's `rule_id`, operation, scope, unit, enforcement point and limit.
`unmatched_events` counts the events that applied to no rule. Without events, both are `null`, which means *not
assessed*, never zero.

This is the line Dhrithi draws: a receipt is a claim, an event is a report of one decision, and neither proves that
no call bypassed the check.

## Many receipts at once

`assess_coverage_many(bundle, receipts, deployments)` reads and digests the bundle once and assesses each receipt
against it. Each result equals what `assess_coverage` gives for the same inputs. In the committed benchmarks the
batch is faster than the pure-Python reference per receipt, while a single call from Python objects is slower; see
[lesson 12](../learn/12-using-it-from-a-service.md#how-fast).
