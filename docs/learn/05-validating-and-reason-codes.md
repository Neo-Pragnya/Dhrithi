---
title: "5. Validating, and reading a reason code"
description: "The order in which Dhrithi checks a record, how to read an issue (code, path, message), and when a problem is a report and when it is an exception."
---

# 5. Validating, and reading a reason code

When Dhrithi refuses something, it says why with a **reason code**: a short, stable string such as
`unknown_field`. Codes do not change between releases, so a program can act on them and a person can look them up.
This lesson shows the order of the checks, how to read an issue, and where every code is listed. Time: about 15
minutes.

## The gates, in order

`dhrithi validate` (and `dhrithi.validate` in Python) checks a record through a fixed series of gates. A record
that fails a gate stops there. The later gates never run, so you get the first real problem, not a cascade of
follow-on errors.

![A valid contract passes all five gates and gets its digest; a repeated key stops at the strict read, schema dhrithi.contract/2 at the schema major, and an extra field at the closed schema](../assets/figures/validation-gates.svg)

1. **Strict read**: the JSON rules from [lesson 3](03-a-document-on-the-wire.md).
2. **Schema major**: the `schema` field must name a major version this reader reads.
3. **Closed schema**: every field present, known, of the right type and in range.
4. **Canonical bytes** and 5. **digest**, from [lesson 4](04-the-same-bytes-everywhere.md). A valid record
   always has them.

Pick a document and step through the gates yourself:

<!-- explainer: validation-gates -->

## A good file and two bad ones

![dhrithi validate on the compiled contract (exit 0), on a copy with 3.0 (float_not_allowed, exit 1), and on a copy with an extra owner field (unknown_field, exit 1)](../assets/flows/validate.svg)

The same session, step by step. First the good file:

<!-- console: data -->
```console
$ dhrithi validate contract.json
{
  "issues": [],
  "kind": "contract",
  "schema": "dhrithi.contract/1",
  "valid": true
}
$ echo $?
0
```

Now write a fraction where the file has an integer, and validate the copy:

<!-- console: data -->
```console
$ sed 's/"limit_inclusive": 3,/"limit_inclusive": 3.0,/' contract.json > float.json
$ dhrithi validate float.json
{
  "issues": [
    {
      "code": "float_not_allowed",
      "message": "numbers with a fraction or exponent are outside the wire profile (byte 120)",
      "path": "$.rules[0].limit_inclusive"
    }
  ],
  "kind": null,
  "schema": null,
  "valid": false
}
$ echo $?
1
```

## Reading an issue

Each entry in `issues` has three parts:

| Part | Here | What it is for |
| --- | --- | --- |
| `code` | `float_not_allowed` | What kind of problem. Stable: programs can branch on it. |
| `path` | `$.rules[0].limit_inclusive` | Where. `$` is the whole document, `.rules` a field, `[0]` the first item. |
| `message` | `numbers with a fraction or exponent … (byte 120)` | A sentence for people. It may name the byte offset. The wording can improve between releases; do not parse it. |

Also look at the report around the issue: `kind` and `schema` are `null` here, because the strict read failed
before the schema was looked at. When the closed-schema gate refuses a record, they are filled in. The exit status
is `1`, a negative answer.

A refused record can have more than one issue when several fields fail the same gate; each has its own path.

## Report or exception?

Dhrithi uses two ways to say no, and the difference matters when you write code:

- **A result.** `validate` is asked "is this record valid?", so "no" is a normal answer: a report with
  `valid: false` and its issues. In the same way, insufficient coverage, a rejected admission or a conflicting
  redelivery are statuses, not errors.
- **An exception.** Other functions need valid input to do their job. `assess_coverage` given a malformed receipt
  raises a `ValidationError` carrying the same `code` and the full list of `issues`.

Every exception is a `DhrithiError` and falls into one of four families:

| Family | Exception class | Example codes |
| --- | --- | --- |
| Validation | `ValidationError` | `duplicate_key`, `unknown_field`, `invalid_request` |
| Compile | `CompileError` (a `ValidationError`) | `ambiguous_source`, `unsatisfiable_bound` |
| Unsupported version | `UnsupportedVersionError` | `unsupported_major`, `store_format_unsupported` |
| Store | `StoreError` | `out_of_scope`, `store_failure` |

On the command line, an exception becomes exit status `2` and a JSON body `{"error": {"code", "message",
"issues"}}`; only `io_error`, for a file that cannot be read, has no `issues`. [Lesson 11](11-using-the-command-line.md)
shows one.

## Find any code

There are 39 reason codes. The table below has all of them. Every row was produced by really triggering the code:
[`examples/reason_codes.py`](../../examples/reason_codes.py) builds a minimal input for each one and records what
Dhrithi returned. Type part of a code or a word from the message to filter:

<!-- explainer: reason-codes -->

For each code with the input that produces it, see the [reason codes reference](../reference/reason-codes.md).
When you are stuck on one, [Troubleshooting](troubleshooting.md) starts from the code.

## What you learned

- Records are checked in a fixed order of gates and stop at the first one they fail.
- An issue is a `code` (stable), a `path` (where) and a `message` (for people).
- "Is it valid?" questions answer with a report. Functions that need valid input raise a `DhrithiError` with
  the same codes; on the command line that is exit status `2`.

Go deeper: [Validation and reason codes](../concepts/validation-and-reason-codes.md).

**Next:** [6. Obligations and coverage](06-obligations-and-coverage.md).
