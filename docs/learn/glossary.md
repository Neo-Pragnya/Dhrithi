---
title: "Glossary"
description: "Every term the Dhrithi docs use, in one or two plain sentences, with a link to where it is explained."
---

# Glossary

Every term used in these docs, in plain words, alphabetically. Each entry links to the page that explains it with
an example.

**Action key** — the worker's name for one attempt. The same key with the same request is a replay. See [Budget
ledger](../concepts/budget-ledger.md#retries-the-action-key).

**Admission** — the decision whether one more attempt may go ahead: admitted exactly when `current + increment <=
limit_inclusive`. The limit itself is allowed. See [Decisions and
verdicts](07-decisions-and-verdicts.md#admission-may-this-action-go-ahead).

**Advisory** — a value carried into a verdict, such as a similarity score, that never changes the verdict's status.
See [Decisions and verdicts](07-decisions-and-verdicts.md#verdict-combining-checks).

**Artifact** — one file named in a manifest. See [Provenance](../concepts/provenance.md#the-manifest).

**Assessment** — the result for one rule in a coverage report: `supported`, `observe_only`, `unsupported`,
`not_claimed`, or `not_evaluated` when identity failed. See [Obligations and
coverage](06-obligations-and-coverage.md#the-four-rule-assessments).

**At-least-once delivery** — a delivery method that never loses a message but may deliver it more than once.
Dhrithi's evidence store expects this. See [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md#the-problem-at-least-once-delivery).

**Batch call** — a function that takes many records at once (`validate_many`, `assess_coverage_many`,
`record_events`) and returns results in input order. See [Using it from a service](12-using-it-from-a-service.md).

**Budget ledger** — the count of reserved attempts per run and rule, kept in the evidence store so every reservation
is decided against the true total. See [Spending within a budget](09-spending-within-a-budget.md). More in [Budget
ledger](../concepts/budget-ledger.md).

**Bundle** — short for *contract bundle*.

**Burn rate** — the bad fraction divided by the error budget. A burn rate of 1 uses the budget exactly as fast as
allowed. See [Observation windows and SLO](../concepts/observation-windows-and-slo.md#from-windows-to-an-slo).

**Canonical bytes** — the one fixed way Dhrithi writes a JSON document: keys sorted, no whitespace, ASCII only,
integers only. Two spellings of the same document give the same canonical bytes. See [The same bytes
everywhere](04-the-same-bytes-everywhere.md#the-canonical-rules).

**Capability pin** — the approved capability ID, artifact SHA-256, protocol major and bundle. See [Capability
binding](../concepts/capability-binding.md#five-inputs-one-join).

**Claim** — what a receipt says a runtime does for one rule: the operation, scope, unit, enforcement point and mode.
A claim is not proof that the runtime does it. See [What Dhrithi
is](01-what-dhrithi-is.md#what-dhrithi-does-not-do).

**Closed schema** — a schema that lists every allowed field. A field it does not list is refused (`unknown_field`),
never ignored. See [A document on the wire](03-a-document-on-the-wire.md#rule-2-the-schema-is-closed).

**Compile** — turn a requirement set into a contract bundle. Comparisons become exact (`< 3` becomes
`limit_inclusive: 2`) and anything ambiguous is refused with a reason code. See [Install and first
run](02-first-run.md#step-1-compile-the-requirement-into-a-contract-bundle).

**Conflict** — a second, different payload arriving under the key of an event already stored. The first payload is
kept and the second is written to a conflict record. See [Keeping evidence](08-keeping-evidence.md). More in
[Evidence store and redelivery](../concepts/evidence-store-and-redelivery.md).

**Consumer state** — the part of a window result a chart or alert should read. Only `measured` carries a value. See
[Observation windows and SLO](../concepts/observation-windows-and-slo.md#what-measured-means).

**Contract bundle** — the record `dhrithi.contract/1`: a subject, a release and the rules that apply, in closed
form. It is named by its digest. See [What Dhrithi is](01-what-dhrithi-is.md#the-three-records).

**Counter reset** — a counter restarting from 0. Declared with `value_before_reset`, the lost count is added back
exactly. See [Observation windows and SLO](../concepts/observation-windows-and-slo.md#resets).

**Coverage** — whether a receipt claims every rule of exactly one bundle, release and deployment, in the way each
rule requires. The result has a status (`supported`, `insufficient_coverage`, `identity_mismatch`,
`unsupported_major`) and two ratios. See [Obligations and coverage](06-obligations-and-coverage.md).

**Decision event** — the record `dhrithi.decision/1`: one admit-or-refuse decision a runtime took, with the amount
already used (`current`), the amount asked for (`requested_increment`) and the limit. Its action must agree with
those numbers. See [Decisions and verdicts](07-decisions-and-verdicts.md#decision-events-one-record-per-decision).

**Deployment** — one running installation of a runtime, named by `deployment_id` (for example `guide-canary-01`). A
receipt from another deployment is an identity mismatch.

**Digest** — the lowercase hex SHA-256 of a document's canonical bytes, 64 characters. It names a bundle exactly:
change any rule and the digest changes. See [The same bytes everywhere](04-the-same-bytes-everywhere.md).

**Duplicate** — the same event (same key, same digest) delivered again. Nothing new is stored and the original
receipt comes back. See [Keeping evidence](08-keeping-evidence.md). More in [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md).

**Effective scopes** — the scopes both requested and granted (requested ∩ granted). See [Capability
binding](../concepts/capability-binding.md).

**Enforcement point** — where a rule is checked: `before_dispatch` (before the call is sent), `after_dispatch` or
`after_export`. A v1 contract always requires `before_dispatch`.

**Epoch** — a number granted to a worker's lease. A write carrying a lower epoch than the highest granted is refused
as `fenced`, so a replaced worker cannot keep spending. See the [budget ledger
reference](../reference/budget-ledger.md). Also called the fencing epoch; see [Budget
ledger](../concepts/budget-ledger.md#replaced-workers-leases-and-fencing-epochs).

**Evidence store** — where decision events are kept, in memory or in a SQLite file, bound to one tenant and
optionally pinned to one deployment. See [Keeping evidence](08-keeping-evidence.md).

**Exercised** — how many decision events applied a rule. It is counted only when you pass decision events to the
coverage check; otherwise it is `null` (not assessed).

**Exit status** — the number a `dhrithi` command returns: `0` a positive answer, `1` a negative answer, `2` an input
error, `3` inconclusive. See [Using the command line](11-using-the-command-line.md).

**Freshness profile** — how old the end reading of a window may be (`max_age_s`), with an ID and a version. See
[Observation windows and SLO](../concepts/observation-windows-and-slo.md#freshness).

**Gate** — one step of validation: strict read, schema major, closed schema, canonical bytes, digest. A record stops
at the first gate it fails. See [Validating](05-validating-and-reason-codes.md#the-gates-in-order).

**Grant** — the scopes one run was given. See [Capability
binding](../concepts/capability-binding.md#five-inputs-one-join).

**Identity conflict** — the same action key sent with a different request. It is refused (`identity_conflict`). See
[Budget ledger](../concepts/budget-ledger.md#retries-the-action-key).

**Identity mismatch** — a receipt or event that names another bundle digest, release, subject or deployment than the
one expected. It is reported before any rule is looked at. See [Install and first
run](02-first-run.md#when-something-does-not-match).

**Integrity conflict** — a verify outcome: evidence that is present contradicts itself. Investigate. See
[Provenance](../concepts/provenance.md#four-outcomes-never-merged).

**Issue** — one problem found in a record: a reason code, a JSON path such as `$.rules[0].limit_inclusive`, and a
message. See [Validating](05-validating-and-reason-codes.md#reading-an-issue).

**Join** — a link the verifier follows: a decision to its deployment's receipt, that receipt to its bundle, the
bundle to the rule. See [Provenance](../concepts/provenance.md#what-verify-checks).

**Layer** — historical characterization, product behaviour or positive control. Layers are kept apart so a fix never
overwrites the old expectation. See [Regression
cases](../concepts/regression-cases.md#the-oracle-book-layers-and-revisions).

**Lease** — a worker's right to work on a run, carrying an epoch. See [Budget
ledger](../concepts/budget-ledger.md#replaced-workers-leases-and-fencing-epochs).

**Major version** — the number after the slash in `schema` (`/1`). A reader refuses a major it does not know with
`unsupported_major`. See [A document on the
wire](03-a-document-on-the-wire.md#rule-3-the-major-version-is-read-first).

**Manifest** — the record `dhrithi.manifest/1`: a list of evidence files, each with a kind, a path and a digest. See
[Proving it later](10-proving-it-later.md). More in [Provenance](../concepts/provenance.md).

**Missing evidence** — a verify outcome: something required is absent. Repair the archive. See
[Provenance](../concepts/provenance.md#four-outcomes-never-merged).

**Mode** — how a runtime handles a rule: `enforce` (it stops a call that would break the limit), `observe` (it only
records it) or `unsupported`. A v1 contract always requires `enforce`.

**Namespace** — tenant, deployment scope and schema major together. An event key is unique only within its
namespace. See [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md#what-the-same-event-means).

**`null`** — in every Dhrithi result, *not assessed* or *unknown*. It never means zero.

**Obligation** — one rule in a requirement set, as people wrote it: an operation, a bound such as `<= 3`, and where
and how it must be enforced. See [Install and first run](02-first-run.md#get-the-example-files).

**Observation window** — a time span `[start, end)` measured by two readings of each counter. See [Observation
windows and SLO](../concepts/observation-windows-and-slo.md).

**Observational** — the number of a bundle's rules whose claim is `observe_only`, out of the rules that must be
enforced.

**Oracle** — a rule that grades a trace as pass, fail or inconclusive, with named checks and reasons. See
[Regression cases](../concepts/regression-cases.md#oracles-checks-reasons-verdicts).

**Oracle book** — the reviewed oracles, kept per input digest and layer. See [Regression
cases](../concepts/regression-cases.md#the-oracle-book-layers-and-revisions).

**Pinned** — an evidence store handle opened with a deployment. It refuses events for any other deployment
(`out_of_scope`). A tenant is either pinned or unpinned within one store, never both. See [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md#tenants-and-pinned-handles).

**Preventive** — the number of a bundle's rules a receipt claims exactly as required (enforced before dispatch), out
of the rules that must be enforced.

**Reason code** — a stable name for one kind of problem, such as `unknown_field`. A code is never renamed or reused.
There are 39. See [Validating](05-validating-and-reason-codes.md) and the [reason
codes](../reference/reason-codes.md).

**Receipt** — the record `dhrithi.receipt/1`: a runtime's claim, for one bundle (by digest) and one deployment, of
how it handles each rule. See [What Dhrithi is](01-what-dhrithi-is.md#the-three-records).

**Redelivery** — the same message arriving again, for example after a lost acknowledgement. See [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md).

**Refund / release** — giving back a slot whose attempt was never sent. Only possible before dispatch. See [Budget
ledger](../concepts/budget-ledger.md#settlement-what-actually-happened).

**Regression case** — an incident turned into a test, with its lineage. See [Regression
cases](../concepts/regression-cases.md#from-incident-to-case).

**Rejection log** — deliveries the evidence store refused before storing, kept with their reason code and raw
SHA-256 but never their content. See [Evidence store and redelivery](../concepts/evidence-store-and-redelivery.md).

**Release** — the version of a product a bundle is compiled for, named by `release_id` (for example `guide-r7`).

**Replay** — a reservation request sent again for an attempt already decided. The earlier answer comes back and
nothing new is spent. See [Spending within a budget](09-spending-within-a-budget.md). More in [Budget
ledger](../concepts/budget-ledger.md).

**Requirement set** — the rules as people wrote them: a subject, its sources at their revisions, and the
obligations. It is the input to compile. See [Install and first run](02-first-run.md#get-the-example-files).

**Reservation** — a request to spend one attempt (or more) against a run's limit, decided by the budget ledger as
`admitted`, `rejected`, `replay`, `identity_conflict` or `fenced`. See [Budget
ledger](../concepts/budget-ledger.md#reserve-before-dispatch).

**Revision** — a numbered change to a reviewed oracle. Earlier revisions are kept. See [Regression
cases](../concepts/regression-cases.md#the-oracle-book-layers-and-revisions).

**Root run** — one run of an agent including everything it starts. A rule with scope `root_run` counts across the
whole run.

**Run-ID idempotence** — a capability binding runs at most once per run ID; repeats return the stored result. See
[Capability binding](../concepts/capability-binding.md#once-per-run).

**Runtime** — the program that runs an agent and dispatches its calls. It enforces limits and writes receipts and
decision events. Dhrithi is not a runtime.

**Sanitizer** — the step that copies only allow-listed fields from an incident and lists the rest by path. See
[Regression cases](../concepts/regression-cases.md#from-incident-to-case).

**Schema** — the `schema` field of a record, such as `dhrithi.contract/1`: the record kind and its major version.
Also the JSON Schema file shipped for each record. See [JSON Schemas](../reference/schemas.md).

**Settlement** — a report of what happened to a reserved attempt: dispatched, succeeded, failed, timed out or
released. See [Budget ledger](../concepts/budget-ledger.md#settlement-what-actually-happened).

**SLI / SLO** — the versioned definition of a good response (SLI), and the share of responses that must be good
(SLO). See [Observation windows and SLO](../concepts/observation-windows-and-slo.md#from-windows-to-an-slo).

**Source** — a document a rule comes from, at a revision: `GUIDE-17` revision `r7`, written `GUIDE-17@r7` in a
bundle.

**Strict reader** — the JSON reader every record goes through first. It refuses repeated keys, fractions, unsafe
integers, non-ASCII text, deep nesting and oversized input. See [A document on the
wire](03-a-document-on-the-wire.md#rule-1-the-json-itself-is-strict).

**Synthetic executed fixture** — real code run on made-up inputs. Every example in this repository is one; none is a
measurement of a production system.

**Tenant** — the owner an evidence store handle works for. Events of different tenants are kept apart. Tenants never
see each other's events, even in one file. See [Evidence store and
redelivery](../concepts/evidence-store-and-redelivery.md#tenants-and-pinned-handles).

**Threshold / breach** — a window breaches when the threshold is at most its burn rate, so equality breaches. See
[Observation windows and SLO](../concepts/observation-windows-and-slo.md#thresholds-and-two-window-alerts).

**Unsafe path** — a manifest path that is absolute, contains `..` or otherwise leaves the folder. It is refused. See
[Provenance](../concepts/provenance.md#why-links-and-outside-paths-are-refused).

**Verdict** — one status from several mandatory checks: `fail` if any failed, else `inconclusive` if any is unknown,
else `pass`. See [Decisions and verdicts](07-decisions-and-verdicts.md#verdict-combining-checks).

**Verify** — checking a folder of evidence against its manifest, offline: every file's digest and every join. See
[Proving it later](10-proving-it-later.md).

**Wire profile** — the strict JSON rules every Dhrithi record follows: no duplicate keys, integers only, ASCII only,
size and depth limits. See [A document on the wire](03-a-document-on-the-wire.md) and the [wire
profile](../reference/wire-profile.md).
