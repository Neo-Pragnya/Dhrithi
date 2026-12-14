---
title: "Glossary"
description: "Every term the Dhrithi docs use, in one or two plain sentences, with a link to where it is explained."
---

# Glossary

Every term used in these docs, in plain words, alphabetically. Each entry links to the page that explains it with
an example.

**Bundle** — short for *contract bundle*.

**Canonical bytes** — the one fixed way Dhrithi writes a JSON document: keys sorted, no whitespace, ASCII only
with `\u` escapes. Two spellings of the same document give the same canonical bytes. See
[Install and first run](02-first-run.md#step-2-check-the-digest-yourself) and the
[wire profile](../reference/wire-profile.md).

**Claim** — what a receipt says a runtime does for one rule: the operation, scope, unit, enforcement point and
mode. A claim is not proof that the runtime does it. See [What Dhrithi is](01-what-dhrithi-is.md#what-dhrithi-does-not-do).

**Compile** — turn a requirement set into a contract bundle. Comparisons become exact (`< 3` becomes
`limit_inclusive: 2`) and anything ambiguous is refused with a reason code. See
[Install and first run](02-first-run.md#step-1-compile-the-requirement-into-a-contract-bundle).

**Contract bundle** — the record `dhrithi.contract/1`: a subject, a release and the rules that apply, in closed
form. It is named by its digest. See [What Dhrithi is](01-what-dhrithi-is.md#the-three-records).

**Coverage** — whether a receipt claims every rule of exactly one bundle, release and deployment, in the way each
rule requires. The result has a status (`supported`, `insufficient_coverage`, `identity_mismatch`,
`unsupported_major`) and two ratios. See [Install and first run](02-first-run.md#step-4-assess-the-receipt).

**Decision event** — the record `dhrithi.decision/1`: one admit-or-refuse decision a runtime took, with the amount
already used (`current`), the amount asked for (`requested_increment`) and the limit. Its action must agree with
those numbers. See [What Dhrithi is](01-what-dhrithi-is.md#the-three-records).

**Deployment** — one running installation of a runtime, named by `deployment_id` (for example
`guide-canary-01`). A receipt from another deployment is an identity mismatch.

**Digest** — the lowercase hex SHA-256 of a document's canonical bytes, 64 characters. It names a bundle exactly:
change any rule and the digest changes. See [Install and first run](02-first-run.md#step-2-check-the-digest-yourself).

**Enforcement point** — where a rule is checked: `before_dispatch` (before the call is sent), `after_dispatch` or
`after_export`. A v1 contract always requires `before_dispatch`.

**Exercised** — how many decision events applied a rule. It is counted only when you pass decision events to the
coverage check; otherwise it is `null` (not assessed).

**Exit status** — the number a `dhrithi` command returns: `0` a positive answer, `1` a negative answer, `2` an
input error, `3` inconclusive. See the [CLI reference](../reference/cli.md).

**Identity mismatch** — a receipt or event that names another bundle digest, release, subject or deployment than
the one expected. It is reported before any rule is looked at. See
[Install and first run](02-first-run.md#when-something-does-not-match).

**Issue** — one problem found in a record: a reason code, a JSON path such as `$.rules[0].limit_inclusive`, and a
message.

**Mode** — how a runtime handles a rule: `enforce` (it stops a call that would break the limit), `observe` (it only
records it) or `unsupported`. A v1 contract always requires `enforce`.

**`null`** — in every Dhrithi result, *not assessed* or *unknown*. It never means zero.

**Obligation** — one rule in a requirement set, as people wrote it: an operation, a bound such as `<= 3`, and where
and how it must be enforced. See [Install and first run](02-first-run.md#get-the-example-files).

**Observational** — the ratio of a bundle's rules for which a receipt claims only observation.

**Preventive** — the ratio of a bundle's rules a receipt claims to enforce before dispatch, as required.

**Reason code** — a stable name for one kind of problem, such as `unknown_field` or `identity_mismatch`. A code is
never renamed or reused. See the [reason codes](../reference/reason-codes.md).

**Receipt** — the record `dhrithi.receipt/1`: a runtime's claim, for one bundle (by digest) and one deployment, of
how it handles each rule. See [What Dhrithi is](01-what-dhrithi-is.md#the-three-records).

**Release** — the version of a product a bundle is compiled for, named by `release_id` (for example `guide-r7`).

**Requirement set** — the rules as people wrote them: a subject, its sources at their revisions, and the
obligations. It is the input to compile. See [Install and first run](02-first-run.md#get-the-example-files).

**Root run** — one run of an agent including everything it starts. A rule with scope `root_run` counts across the
whole run.

**Runtime** — the program that runs an agent and dispatches its calls. It enforces limits and writes receipts
and decision events. Dhrithi is not a runtime.

**Schema** — the `schema` field of a record, such as `dhrithi.contract/1`: the record kind and its major version.
Also the JSON Schema file shipped for each record. See [JSON Schemas](../reference/schemas.md).

**Source** — a document a rule comes from, at a revision: `GUIDE-17` revision `r7`, written `GUIDE-17@r7` in a
bundle.

**Synthetic executed fixture** — real code run on made-up inputs. Every example in this repository is one; none is
a measurement of a production system.

**Wire profile** — the strict JSON rules every Dhrithi record follows: no duplicate keys, integers only, ASCII only,
size and depth limits. See the [wire profile](../reference/wire-profile.md).
