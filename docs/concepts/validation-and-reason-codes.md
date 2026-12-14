---
title: "Validation and reason codes"
description: "The order in which Dhrithi checks input, why it stops at the first failing gate, and how reason codes, reports and exceptions fit together."
---

# Validation and reason codes

Every Dhrithi operation starts by deciding whether its input can be trusted to mean what it says. This page explains
how that decision is made, why the checks run in a fixed order, and how the result is reported: as a stable
**reason code**, inside either a report or an exception. Lesson [5](../learn/05-validating-and-reason-codes.md) is the
hands-on version; the [reason codes reference](../reference/reason-codes.md) lists all 39 codes with a real input
for each.

![A valid contract passes all five gates; a repeated key stops at the strict read, a newer major at the schema major, an extra field at the closed schema](../assets/figures/validation-gates.svg)

## Gates, in a fixed order

Validation is a series of gates:

1. **Strict read.** The text must be one JSON value under the [wire profile](wire-and-canonical-bytes.md).
2. **Schema major.** The `schema` field must name a record kind and a major version this reader knows.
3. **Closed schema.** Every required field present, no unknown field, each value of the right type, in range and
   from the allowed set.
4. **Record rules.** Rules that span fields: unique `rule_id`s, and for a decision, an `action` that agrees with
   `current + requested_increment <= limit_inclusive`.

A valid record then has canonical bytes and a digest.

The order matters for what you are told:

- **A later gate assumes the earlier ones held.** The closed-schema check can only talk about fields if the text
  was read as one unambiguous object. Running it on a document with a repeated key would report on one arbitrary
  reading of it.
- **The first real problem is the one reported.** A document with a newer major version gets exactly one issue,
  `unsupported_major`, not a list of "unknown field" errors for every field that version added.
- **Within a gate, everything is reported.** The closed-schema gate lists every missing, unknown or mistyped field
  it finds, each as its own issue with its own path. A receipt with only a `schema` field gets six
  `missing_field` issues.

Other operations put their own checks after these. Coverage checks identity before any rule; an import checks the
store's scope and the bundle join after validating the event.

## What an issue says

An issue has three parts:

- `code`, from a fixed list of 39. A code is never renamed or reused with another meaning, so programs can branch on
  it.
- `path`, a JSON path to the value: `$` is the document, `.field` a member, `[n]` an array item. For input to a
  function with several arguments, the path starts with the argument's name: `$.receipt.producer`,
  `$.requirements.obligations[0].source`.
- `message`, a sentence for people. It may give a byte offset (`(byte 120)`) for strict-read problems. Its wording
  may improve between releases.

## Report or exception

Dhrithi separates two situations:

- **The question was "is this valid?"** `validate` returns a `ValidationReport`: `valid`, `kind`, `schema` and the
  `issues`. An invalid record is a normal answer, not an error.
- **The function needed valid input to do something else.** `assess_coverage`, `record_event`, `compile_contract`,
  `reserve`, `build_manifest` and the others raise a `DhrithiError` with `code` (the leading code) and `issues`
  (all of them). The same input gives the same codes as `validate` would.

And one more rule follows from it: **a valid input with a negative outcome is never an exception.** Insufficient
coverage, an identity mismatch, a rejected admission, a conflicting redelivery, a failed verdict and a verification
finding are all statuses in a normal result. So `except DhrithiError` means "the input was malformed", and never
hides a "no".

## Families

The exception class says which kind of problem it is:

| Family | Class | Meaning |
| --- | --- | --- |
| `validation` | `ValidationError` | The input is malformed, outside the profile, or not a valid record |
| `compile` | `CompileError` (a `ValidationError`) | A requirement set is ambiguous or cannot be expressed as a v1 contract |
| `unsupported_version` | `UnsupportedVersionError` | A schema major, or a store file format, this build does not read |
| `store` | `StoreError` | The evidence store refused (scope) or failed (I/O, locking) |

`CompileError` being a `ValidationError` lets code that treats all bad input alike catch one class.

## Compilation refuses to guess

Compiling a requirement set is where ambiguity is most tempting to paper over, so it has its own codes. A bound
without a comparison is `ambiguous_boundary`, not "probably inclusive". A source declared at two revisions is
`ambiguous_source`. A comparison that expresses a minimum (`>=`) is `unsupported_comparison`, because a v1 contract
expresses ceilings only. A rule that needs a unit, scope, enforcement point or mode a v1 contract cannot express is
refused with the matching `unsupported_*` code, rather than compiled into something weaker.

## On the command line

The CLI maps the same distinction to exit statuses: a report with a negative answer is `1`, an exception is `2`
with the body `{"error": {"code", "message", "issues"}}`, and a file that cannot be read is `2` with the CLI's own
code `io_error`. See [lesson 11](../learn/11-using-the-command-line.md).
