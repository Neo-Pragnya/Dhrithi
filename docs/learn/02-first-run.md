---
title: "2. Install and first run"
description: "Install dhrithi, compile a requirement, and check a runtime's receipt against it, from the command line and from Python."
---

# 2. Install and first run

This page installs Dhrithi and runs it on the example from [lesson 1](01-what-dhrithi-is.md): compile a written
limit into a contract bundle, then check a runtime's receipt against it. You will do it once on the command line
and once in Python, and read every line of the output. Time: about 10 minutes.

## Install

You need Python 3.11 or newer. Dhrithi has no other dependencies: the wheel carries its own compiled core.

```bash
python3 -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install --quiet dhrithi        # --quiet: no progress lines
```

Check that the command is there. It prints `dhrithi` and the version you installed; when this page was last
checked, that was:

<!-- console: data -->
```console
$ dhrithi --version
dhrithi 0.1.2
```

The package gives you two things: the `dhrithi` command and the `dhrithi` Python module. Both call the same core,
so they always give the same answers.

## Get the example files

The examples use two small files from the repository's
[`examples/data/`](../../examples/data/requirements.json) folder. They are a **synthetic fixture**: realistic, but
made up for the docs. Either clone the repository (`git clone https://github.com/Neo-Pragnya/Dhrithi.git`) and
work in its `examples/` folder, or copy the layout: make a folder, and inside it a folder named `data` holding the
two files below. Run the command-line steps from inside `data/`, and the Python script at the end from the folder
above it.

`requirements.json` is the rule as people wrote it, a **requirement set**:

<!-- example: data/requirements.json -->
```json
{
  "subject": "guide-agent",
  "sources": [{"id": "GUIDE-17", "revision": "r7"}],
  "obligations": [
    {
      "rule_id": "retrieval-attempt-ceiling",
      "source": "GUIDE-17",
      "operation": "retrieve",
      "scope": "root_run",
      "unit": "reserved_attempts",
      "enforcement_point": "before_dispatch",
      "mode": "enforce",
      "bound": {"comparison": "<=", "limit": 3}
    }
  ]
}
```

- `subject` is what the rules are about, here the `guide-agent`.
- `sources` lists the documents the rules come from, each at a revision.
- Each entry in `obligations` is one rule. This one says: the `retrieve` operation may use at most (`<=`) 3
  `reserved_attempts` per `root_run` (one run of the agent, including everything it starts), checked
  `before_dispatch` (before the call is sent), and the runtime must `enforce` it, not just watch it.

`receipt.json` is what a runtime would send to claim it enforces that rule:

<!-- example: data/receipt.json -->
```json
{
  "schema": "dhrithi.receipt/1",
  "producer": "fixture-runtime",
  "deployment_id": "guide-canary-01",
  "subject": "guide-agent",
  "release_id": "guide-r7",
  "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
  "coverage": [
    {
      "rule_id": "retrieval-attempt-ceiling",
      "operation": "retrieve",
      "scope": "root_run",
      "unit": "reserved_attempts",
      "enforcement_point": "before_dispatch",
      "mode": "enforce"
    }
  ]
}
```

It names the bundle it is about by digest (`bundle_sha256`), says which deployment wrote it
(`deployment_id`), and lists one claim per rule in `coverage`.

## The whole session at a glance

![Install and first run: dhrithi --version, compile, digest, validate and coverage, each with its real output](../assets/flows/first-run.svg)

The animation replays a real session; the same commands and outputs are below, one at a time.

## Step 1: compile the requirement into a contract bundle

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json
{
  "bundle": {
    "release_id": "guide-r7",
    "rules": [
      {
        "enforcement_point": "before_dispatch",
        "limit_inclusive": 3,
        "operation": "retrieve",
        "required_mode": "enforce",
        "rule_id": "retrieval-attempt-ceiling",
        "scope": "root_run",
        "source_id": "GUIDE-17@r7",
        "unit": "reserved_attempts"
      }
    ],
    "schema": "dhrithi.contract/1",
    "subject": "guide-agent"
  },
  "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
}
```

Reading the output:

- `bundle` is the **contract bundle**. Its `rules` hold the same rule in closed form: `limit_inclusive: 3`
  (the `<=` comparison made exact), `source_id: "GUIDE-17@r7"` (source and revision in one string) and
  `required_mode: "enforce"`.
- `bundle.schema` is `dhrithi.contract/1`: the record kind (`contract`) and its major version (`1`).
- `release_id` is the release you passed with `--release`. A receipt for another release will not match.
- `bundle_sha256` is the bundle's **digest**. It is the bundle's name from now on.
- `--out contract.json` also wrote the bare bundle to a file for the next steps.

## Step 2: check the digest yourself

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ dhrithi digest contract.json
{
  "canonical": "{\"release_id\":\"guide-r7\",\"rules\":[{\"enforcement_point\":\"before_dispatch\",\"limit_inclusive\":3,\"operation\":\"retrieve\",\"required_mode\":\"enforce\",\"rule_id\":\"retrieval-attempt-ceiling\",\"scope\":\"root_run\",\"source_id\":\"GUIDE-17@r7\",\"unit\":\"reserved_attempts\"}],\"schema\":\"dhrithi.contract/1\",\"subject\":\"guide-agent\"}",
  "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
}
```

`canonical` is the bundle written the one canonical way: keys sorted, no spaces, ASCII only. `sha256` is the
SHA-256 of exactly those bytes, and it equals `bundle_sha256` from step 1. Anyone with the file can recompute it,
in any language, and get the same 64 characters.

## Step 3: validate the bundle

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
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

- `valid: true` and an empty `issues` list: the bundle passes every check.
- `kind` and `schema` say what it was checked as. Dhrithi worked it out from the `schema` field.
- The exit status is `0`. A record that fails gives exit status `1` and one entry in `issues` per problem, each
  with a stable **reason code** ([lesson 5](05-validating-and-reason-codes.md) reads them).

### What a bad file looks like

`validate` checks a record in a fixed order of gates and stops at the first one it fails. Pick a document below and
step through the gates; each result was recorded from a real call to `dhrithi.validate`. (On GitHub, where the
stepper does not run, the same record is in the [validation gates data](../../website/src/data/validation-gates.json).)

<!-- explainer: validation-gates -->

## Step 4: assess the receipt

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01
{
  "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
  "deployment_id": "guide-canary-01",
  "evidence": {
    "complete": "not_assessed",
    "exercised": "not_assessed",
    "supported": "claimed_by_receipt"
  },
  "observational": {
    "covered": 0,
    "total": 1
  },
  "preventive": {
    "covered": 1,
    "total": 1
  },
  "reasons": [],
  "rules": [
    {
      "assessment": "supported",
      "exercised": null,
      "mismatches": [],
      "rule_id": "retrieval-attempt-ceiling",
      "source_id": "GUIDE-17@r7"
    }
  ],
  "status": "supported",
  "unmatched_events": null
}
$ echo $?
0
```

Every field, top to bottom:

| Field | Value here | Meaning |
| --- | --- | --- |
| `bundle_sha256` | `259b6677…` | The bundle the report is about. |
| `deployment_id` | `guide-canary-01` | The deployment you expected the receipt to come from (`--deployment`). |
| `evidence.supported` | `claimed_by_receipt` | Support comes from the receipt's claim, nothing more. |
| `evidence.exercised` | `not_assessed` | No decision events were given, so nothing was counted. |
| `evidence.complete` | `not_assessed` | Whether every call went through the check is never assessed. |
| `observational` | `0` of `1` | Rules for which the receipt claims only observation: none. |
| `preventive` | `1` of `1` | Rules the receipt claims to enforce before dispatch, as required: all of them. |
| `reasons` | `[]` | No identity problem (wrong bundle, release, subject or deployment). |
| `rules[0].assessment` | `supported` | This rule is claimed exactly as the bundle requires. |
| `rules[0].exercised` | `null` | Not counted: `null` always means *not assessed*, never zero. |
| `status` | `supported` | The overall answer. Exit status `0`. |

## The same thing in Python

This script does steps 1, 3 and 4 in Python. It is
[`examples/first_run.py`](../../examples/first_run.py), run from the `examples/` folder (or the folder above your `data/`):

<!-- example: first_run.py -->
```python
"""First run: compile a requirement, check the bundle, and assess a runtime's receipt against it.

Reads data/requirements.json and data/receipt.json (a synthetic fixture, not a real runtime's output) and
prints each result with the field names the docs explain in "Install and first run".
"""

import json
from pathlib import Path

import dhrithi

requirements = json.loads(Path("data/requirements.json").read_text(encoding="utf-8"))
receipt = json.loads(Path("data/receipt.json").read_text(encoding="utf-8"))

# 1. Compile the requirement set into a contract bundle for release guide-r7.
bundle = dhrithi.compile_contract(requirements, "guide-r7")
print("bundle_sha256:", bundle.bundle_sha256)
rule = bundle.bundle["rules"][0]
print("rule:", rule["rule_id"], "limit_inclusive =", rule["limit_inclusive"])

# 2. The bundle is a valid dhrithi.contract/1 record.
report = dhrithi.validate(bundle.bundle)
print("valid:", report.valid, "| kind:", report.kind, "| issues:", list(report.codes))

# 3. Does the runtime's receipt claim every rule of exactly this bundle, at this deployment?
coverage = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01")
print("coverage status:", coverage.status)
print("preventive:", coverage.preventive)
print("observational:", coverage.observational)
for r in coverage.rules:
    print("rule", r.rule_id, "->", r.assessment)
print("evidence:", dict(sorted(coverage.evidence.items())))
```

Its output, exactly as the docs check records it:

<!-- expected: first_run.py -->
```text
bundle_sha256: 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
rule: retrieval-attempt-ceiling limit_inclusive = 3
valid: True | kind: contract | issues: []
coverage status: supported
preventive: Ratio(covered=1, total=1)
observational: Ratio(covered=0, total=1)
rule retrieval-attempt-ceiling -> supported
evidence: {'complete': 'not_assessed', 'exercised': 'not_assessed', 'supported': 'claimed_by_receipt'}
```

Line by line:

1. `bundle_sha256:` is the same digest the command line printed. Python and the CLI share one core.
2. `rule:` is the compiled rule: its ID and `limit_inclusive = 3`.
3. `valid: True | kind: contract | issues: []`: the report from `dhrithi.validate`. `issues` holds reason codes
   when something is wrong; `report.codes` lists just the codes.
4. `coverage status: supported` is a `CoverageStatus` value. These are string enums, so
   `coverage.status == "supported"` is true.
5. `preventive: Ratio(covered=1, total=1)`: a ratio always keeps its denominator, so "1 of 1" never shrinks to
   "100 %" without saying of what.
6. `observational: Ratio(covered=0, total=1)`: no rule is claimed as observe-only.
7. `rule retrieval-attempt-ceiling -> supported`: one line per rule of the bundle.
8. `evidence:` says what each conclusion rests on, as in the table above.

## When something does not match

Ask for the wrong deployment and the answer changes, without any rule being looked at:

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-02 | grep -A 6 '"reasons"'
  "reasons": [
    {
      "code": "identity_mismatch",
      "expected": "guide-canary-02",
      "field": "deployment_id",
      "found": "guide-canary-01"
    }
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-02 > /dev/null; echo "exit $?"
exit 1
```

The receipt came from `guide-canary-01`, so the status is `identity_mismatch` with a reason that names the field,
what was expected and what was found. Dhrithi checks identity (bundle digest, release, subject, deployment)
**before** any rule, so a receipt for something else is never reported as partial coverage. The exit status is
`1`, a negative answer, which a script or CI job can act on.

## What you learned

- `pip install dhrithi` gives you the `dhrithi` command and module. They share one core.
- `compile` turns a requirement set into a contract bundle and its digest; `digest` recomputes the digest from the
  canonical bytes; `validate` checks a record; `coverage` checks a receipt against a bundle.
- Exit status `0` means a positive answer, `1` a negative one. `null` means not assessed, never zero.

**Next:** [3. A document on the wire](03-a-document-on-the-wire.md): why the schemas are closed and what a schema
version means.
