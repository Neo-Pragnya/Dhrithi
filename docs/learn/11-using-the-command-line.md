---
title: "11. Using the command line"
description: "The dhrithi command: JSON in, JSON out, and an exit status a script or CI job can act on."
---

# 11. Using the command line

Everything in lessons 2 to 10 can be done from a shell with the `dhrithi` command. Every command prints JSON to
standard output, and its **exit status** carries the answer, so a CI job can act on it without parsing anything.
Time: about 15 minutes.

Each block below was run in a fresh copy of the repository's `examples/data/` folder, and its output is checked on
every docs build.

## Exit status: the answer in one number

| Exit | Meaning |
| --- | --- |
| `0` | A positive answer: valid, supported, admitted, accepted or duplicate, pass |
| `1` | A negative answer: invalid record, coverage not supported, rejected admission, a conflicting or rejected event, fail |
| `2` | An input error: unreadable file, malformed JSON where a record is needed, bad arguments |
| `3` | Inconclusive: a verdict with an unknown check, or evidence that is missing |

## The everyday commands

Compile, digest and validate you have met in [lesson 2](02-first-run.md). Coverage, with the deployment you
expect:

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01 | grep '"status"'
  "status": "supported",
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01 > /dev/null; echo "exit $?"
exit 0
```

Pass decision events with `--events` (a JSON array) to count how often each rule was exercised:

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ (printf '['; cat decision.json; printf ']') > events.json
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01 --events events.json | grep -e '"exercised"' -e '"unmatched_events"'
    "exercised": "assessed_from_events",
      "exercised": 1,
  "unmatched_events": 0
```

## Admission and verdicts

The admission rule from [lesson 7](07-decisions-and-verdicts.md):

<!-- console: data -->
```console
$ dhrithi admission --current 3 --increment 1 --limit 3
{
  "action": "reject_before_dispatch",
  "admitted": false,
  "current": 3,
  "increment": 1,
  "limit_inclusive": 3,
  "used_after": 3
}
$ echo $?
1
```

A verdict reads a file with a `mandatory` list (and an optional `advisory` list):

<!-- console: data -->
```console
$ echo '{"mandatory": ["pass", "unknown"]}' > checks.json
$ dhrithi verdict checks.json
{
  "advisory": [],
  "failed": [],
  "missing": [
    "mandatory[1]"
  ],
  "passed": [
    "mandatory[0]"
  ],
  "status": "inconclusive",
  "total": 2
}
$ echo $?
3
```

The unknown check makes the verdict `inconclusive`, exit `3`. It is listed under `missing` by its position,
`mandatory[1]`, because it was given as a bare status. Give `{"check_id": …, "status": …}` objects to name
checks.

## Keeping evidence

`dhrithi import` validates decision events and imports them. Without `--store` it uses an in-memory store, a dry
run:

<!-- console: data -->
```console
$ dhrithi import decision.json decision.json --tenant tenant-a --deployment guide-canary-01
{
  "results": [
    {
      "conflict": null,
      "delivered_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
      "file": "decision.json",
      "receipt": {
        "deployment_scope": "guide-canary-01",
        "event_id": "evt-004",
        "payload_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
        "producer": "fixture-runtime",
        "schema_major": 1,
        "sequence": 1,
        "tenant": "tenant-a"
      },
      "status": "accepted"
    },
    {
      "conflict": null,
      "delivered_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
      "file": "decision.json",
      "receipt": {
        "deployment_scope": "guide-canary-01",
        "event_id": "evt-004",
        "payload_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
        "producer": "fixture-runtime",
        "schema_major": 1,
        "sequence": 1,
        "tenant": "tenant-a"
      },
      "status": "duplicate"
    }
  ]
}
$ echo $?
0
```

The second copy of the same file is a `duplicate`, and the exit status is still `0`. Add `--store evidence.db` to
keep the events in a SQLite file.

## When the input itself is wrong

An input error is exit `2`, with a JSON body that names the code. A file with a repeated key, given to a command
that needs a valid document:

<!-- console: data -->
```console
$ echo '{"a": 1, "a": 2}' > dup.json
$ dhrithi digest dup.json
{
  "error": {
    "code": "duplicate_key",
    "issues": [
      {
        "code": "duplicate_key",
        "message": "duplicate key \"a\" (byte 14)",
        "path": "$.a"
      }
    ],
    "message": "duplicate key \"a\" (byte 14)"
  }
}
$ echo $?
2
```

A file that does not exist gives the command line's own code, `io_error`. It is not one of the 39 reason codes,
because the package never read anything:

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

Note the difference from `validate` on a readable file that breaks the rules: that is a valid question with a
negative answer, so it prints a report and exits `1` ([lesson 5](05-validating-and-reason-codes.md)).

## Schemas

Every record kind has a JSON Schema in the package. `dhrithi schema` lists them, and `dhrithi schema NAME` prints
one:

<!-- console: data -->
```console
$ dhrithi schema | grep -c .
35
$ dhrithi schema contract | head -4
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Dhrithi contract v1 pilot",
  "type": "object",
```

## In a CI job

Because the answer is in the exit status, a check is one line. This fails the job unless the receipt covers the
bundle:

```sh
dhrithi coverage --bundle contract.json --receipt receipt.json --deployment "$DEPLOYMENT" > coverage.json
```

The report is kept in `coverage.json` for the record either way.

## What you learned

- JSON out, and the answer in the exit status: `0` yes, `1` no, `2` bad input, `3` inconclusive.
- An input error prints `{"error": {"code", "message", …}}`.

All commands, including the budget ledger, manifest, signal and regression commands, are in the
[CLI reference](../reference/cli.md).

**Next:** [12. Using it from a service](12-using-it-from-a-service.md).
