---
title: "CLI"
description: "Every dhrithi command, its exit statuses, and the error body it prints for bad input."
---

# CLI

`dhrithi <command> …` (also `python -m dhrithi`). Every command prints JSON to standard output. A file argument
of `-` reads standard input. [Lesson 11](../learn/11-using-the-command-line.md) introduces the everyday commands
with checked examples.

| Exit | Meaning |
| --- | --- |
| 0 | OK: valid, supported, admitted, accepted or duplicate, pass |
| 1 | A negative answer: invalid record, insufficient coverage or identity mismatch, incompatible target, rejected admission, a conflicting or rejected event, a failed verdict |
| 2 | Input error: unreadable file, not JSON, wrong arguments (the error envelope is printed) |
| 3 | Inconclusive verdict |

| Command | Does |
| --- | --- |
| `dhrithi validate FILE [--kind contract\|receipt\|decision]` | Validate a v1 record; prints the report. Content that is not profile JSON (including text that is not JSON at all) is an invalid record, exit 1; an unreadable file is exit 2 |
| `dhrithi digest FILE` | Canonical bytes and SHA-256 of a JSON document |
| `dhrithi compile REQUIREMENTS --release RELEASE_ID [--out FILE]` | Compile a requirement set; prints `{bundle, bundle_sha256}`, and `--out` writes the bare bundle |
| `dhrithi target --bundle FILE --target FILE` | Compare a bundle with a target's declared capabilities |
| `dhrithi coverage --bundle FILE --receipt FILE --deployment ID [--events FILE]` | Assess a receipt (events: a JSON array of decisions) |
| `dhrithi import FILE… --tenant T [--deployment ID] [--store PATH] [--bundle FILE]` | Import decision events; in memory unless `--store` is given |
| `dhrithi admission --current N --increment N --limit N` | Evaluate the inclusive admission boundary |
| `dhrithi verdict FILE` | Aggregate `{"mandatory": […], "advisory": […]}` |
| `dhrithi conformance-adapter` | Answer one specification-runner request on standard input |
| `dhrithi --version` | Print `dhrithi <version>` |

Example, run in the repository's `examples/data/` folder:

<!-- console: data -->
```console
$ dhrithi admission --current 2 --increment 1 --limit 2
{
  "action": "reject_before_dispatch",
  "admitted": false,
  "current": 2,
  "increment": 1,
  "limit_inclusive": 2,
  "used_after": 2
}
$ echo $?
1
```

## Errors

An input error (exit 2) prints the error body and nothing else:

```json
{"error": {"code": "duplicate_key", "message": "...", "issues": [{"code": "...", "message": "...", "path": "..."}]}}
```

`code` is one of the [reason codes](reason-codes.md). A file that cannot be read is the CLI's own code
`io_error`. From 0.1.2 its body has the same shape as every other error body, with `issues: []`; before 0.1.2 it
had no `issues` key ([open question 23](../open-questions.md#23-the-io_error-body-carries-issues), decided):

<!-- console: data -->
```console
$ dhrithi validate no-such-file.json
{
  "error": {
    "code": "io_error",
    "issues": [],
    "message": "[Errno 2] No such file or directory: 'no-such-file.json'"
  }
}
$ echo $?
2
```

`validate` on a readable file that breaks the rules is not an input error: it prints a report with
`valid: false` and exits 1.

## `dhrithi conformance-adapter`

Reads one request `{"operation": …, "input": …}` from standard input and writes one answer, for the
specification's runner. From 0.1.1, a malformed request is an input error: standard input that is not UTF-8 or not
JSON (`invalid_json`), a request that is not an object or has no `input` (`invalid_request`), and an `operation`
that is not a string (`unknown_operation`) all exit 2 with the error body above, `{"error": {"code", "message",
"issues"}}`. An unknown operation also exits 2. Invalid input inside a well-formed request exits 1, and so does JSON
whose values break the profile (a float, a duplicate key). In 0.1.0, a malformed request exited 1 with
`{"error": {"code", "message"}}`, and standard input that was not UTF-8 could end in a traceback.

Three malformed requests: a lone `{`, one byte that is not UTF-8 (`\377`), and an object with no `input`:

<!-- console: data -->
```console
$ printf '{' | dhrithi conformance-adapter
{"error": {"code": "invalid_json", "message": "expected a string key (byte 1)", "issues": [{"code": "invalid_json", "path": "$", "message": "expected a string key (byte 1)"}]}}
$ echo $?
2
$ printf '\377' | dhrithi conformance-adapter
{"error": {"code": "invalid_json", "message": "document is not UTF-8", "issues": [{"code": "invalid_json", "path": "$", "message": "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte"}]}}
$ echo $?
2
$ echo '{"operation": "verdict"}' | dhrithi conformance-adapter
{"error": {"code": "invalid_request", "message": "the request has no 'input'", "issues": []}}
$ echo $?
2
```

## Budget ledger and evidence commands

| Command | Does | Exit |
| --- | --- | --- |
| `dhrithi budget reserve FILE --store PATH --tenant T [--deployment ID]` | Reserve one attempt from a `dhrithi.reservation/1` request | 0 admitted (or a replay of an admission), 1 otherwise |
| `dhrithi budget observe FILE --store PATH --tenant T [--deployment ID]` | Record a `dhrithi.settlement/1` observation | 0 recorded or duplicate, 1 otherwise |
| `dhrithi budget grant-epoch --run ID --lease ID --store PATH --tenant T` | Grant the next fencing epoch of a lease | 0 |
| `dhrithi budget state --run ID --store PATH --tenant T` | Ledger rows, reservations and audit log of a run | 0 |
| `dhrithi verify DIR_OR_MANIFEST` | Verify an evidence manifest offline | 0 verified, 1 conflict or invalid, 3 missing evidence, 2 bad manifest |
| `dhrithi diff OLD NEW [--migration FILE]` | Semantic diff of two bundles | 0 unchanged, revised or migrated; 1 migration required |

See [Budget ledger](budget-ledger.md) and [Evidence manifest and offline verifier](provenance.md).

## Observation, SLO, binding and regression commands

Each command reads one request file and chooses the operation from its `schema`. A schema from another
family is an input error (exit 2).

| Command | Accepts | Exit 1 | Exit 3 |
| --- | --- | --- | --- |
| `dhrithi obs FILE` | `dhrithi.obs-window/1`, `dhrithi.obs-events/1`, `dhrithi.obs-series/1` | — | `unknown`, `incomplete`, `stale`, `zero_traffic`, unusable events |
| `dhrithi slo FILE` | `dhrithi.slo-window/1`, `-alert/1`, `-experiment/1`, `-fixtures/1`, `-series/1` | `definition_mismatch`, `firing`, `aborted`, fixtures `fail` | `insufficient_traffic`, `incomplete`, `inconclusive` |
| `dhrithi bind FILE` | `dhrithi.bind-request/1` | a `rejected` binding | an `unresolved` binding |
| `dhrithi regress FILE [--book BOOK]` | `dhrithi.regression-candidate/1`, `case-evaluation/1`, `oracle-review/1` (needs `--book`, rewrites it), `evaluation-manifest/1`, `causal-check/1` | `fail`, `refused`, an expectation that does not hold | `inconclusive` |

See [observation windows](observation-windows.md), [SLO evaluation](slo.md),
[capability binding](capability-binding.md) and [regression cases](regression-cases.md).

## Schemas

| Command | Does | Exit |
| --- | --- | --- |
| `dhrithi schema` | List the records that have a shipped JSON Schema | 0 |
| `dhrithi schema NAME` | Print one schema (`dhrithi.obs-window/1`, `obs-window/1` or `obs-window`) | 0, or 2 for an unknown name |
