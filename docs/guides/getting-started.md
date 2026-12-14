---
title: "Getting started"
description: "Install Dhrithi and use each main part once, on the command line and in Python, in about five minutes."
---

# Getting started

This page is the short path: install, then use each main part of Dhrithi once. Every command and output below is
run on each docs build, in a copy of the repository's `examples/data/` folder (a synthetic fixture). For the same
ground explained step by step, follow the [Learn track](../learn/01-what-dhrithi-is.md).

## Install

```bash
pip install dhrithi        # CPython 3.11+, no runtime dependencies
dhrithi --version
```

## 1. Compile a requirement

`requirements.json` says: at most 3 retrieval attempts per run, enforced before dispatch.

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

Compile it for release `guide-r7`, and check its digest:

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json | grep bundle_sha256
  "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
$ dhrithi digest contract.json | grep sha256
  "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
```

The bundle's name is its digest. The [wire profile](../reference/wire-profile.md) defines the bytes it is computed
over.

## 2. Check a runtime's receipt

A runtime writes a receipt naming that digest. Check it, for the deployment you expect it from:

<!-- console: data -->
```console
$ dhrithi compile requirements.json --release guide-r7 --out contract.json > /dev/null
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01 | grep -A 3 -e '"status"' -e '"preventive"'
  "preventive": {
    "covered": 1,
    "total": 1
  },
--
  "status": "supported",
  "unmatched_events": null
}
$ dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01 > /dev/null; echo "exit $?"
exit 0
```

The receipt is a claim. Pass `--events FILE` (a JSON array of decision events) to count how often each rule was
exercised. See [coverage](../concepts/coverage.md).

## 3. Admit or reject

<!-- console: data -->
```console
$ dhrithi admission --current 3 --increment 1 --limit 3 | grep action
  "action": "reject_before_dispatch",
$ dhrithi admission --current 3 --increment 1 --limit 3 > /dev/null; echo "exit $?"
exit 1
```

Admission is inclusive: `current + increment <= limit` admits. A fourth attempt under "at most 3" is rejected, and
the exit status `1` says so to a script.

## 4. All of it in Python

[`examples/quick_start.py`](../../examples/quick_start.py), run from the `examples/` folder:

<!-- example: quick_start.py -->
```python
"""Quick start: the main parts of Dhrithi in one short script.

Compiles a requirement into a contract bundle, checks a runtime's receipt against it, decides one admission,
keeps a decision event (twice, to show a redelivery is harmless) and combines the checks into a verdict. Reads the
synthetic fixture in examples/data/. Run from the examples/ folder.
"""

import json
from pathlib import Path

import dhrithi

data = Path("data")
requirements = json.loads((data / "requirements.json").read_text(encoding="utf-8"))
receipt = json.loads((data / "receipt.json").read_text(encoding="utf-8"))
decision = json.loads((data / "decision.json").read_text(encoding="utf-8"))

# 1. The rule as people wrote it becomes a contract bundle, named by its digest.
bundle = dhrithi.compile_contract(requirements, "guide-r7")
print("bundle:", bundle.bundle_sha256)

# 2. Does the runtime's receipt claim every rule of this bundle, at this deployment?
coverage = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01", [decision])
print("coverage:", coverage.status)
print("rules enforced as required:", coverage.preventive.covered, "of", coverage.preventive.total)

# 3. May a fourth attempt go ahead under "at most 3"?
admission = dhrithi.evaluate_admission(current=3, increment=1, limit_inclusive=3)
print("admission:", admission.action)

# 4. Keep the runtime's decision event. The same delivery again is recognised as a duplicate.
store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
print("import:", dhrithi.record_event(store, decision, bundle=bundle.bundle).status)
print("again:", dhrithi.record_event(store, decision, bundle=bundle.bundle).status)

# 5. Combine mandatory checks: any fail is a fail, any unknown is inconclusive.
verdict = dhrithi.aggregate_verdict(
    [dhrithi.CheckResult("coverage", "pass"), dhrithi.CheckResult("task-result", "unknown")]
)
print("verdict:", verdict.status, "| missing:", list(verdict.missing))
```

It prints:

<!-- expected: quick_start.py -->
```text
bundle: 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
coverage: supported
rules enforced as required: 1 of 1
admission: reject_before_dispatch
import: accepted
again: duplicate
verdict: inconclusive | missing: ['task-result']
```

- `coverage: supported`, with 1 of 1 rules enforced as required: the receipt claims the one rule exactly as the
  bundle requires, and the decision event counts as an exercised case.
- `admission: reject_before_dispatch`: 3 + 1 is more than 3.
- `import: accepted`, then `again: duplicate`: a redelivered event is stored once.
- `verdict: inconclusive`: the task result is `unknown`, and an unknown is never treated as a pass.

## 5. Keep evidence on disk

`EvidenceStore.open(path, tenant, deployment)` keeps events in a SQLite file, each import in one transaction.
Malformed events raise a `DhrithiError` with a reason code and are logged in `store.rejections()`:

```python
import dhrithi

with dhrithi.EvidenceStore.open("evidence.db", "tenant-a", "guide-canary-01") as store:
    for line in open("decisions.jsonl", encoding="utf-8"):
        try:
            outcome = dhrithi.record_event(store, line)
            print(outcome.status, outcome.receipt.sequence)  # accepted / duplicate / conflict
        except dhrithi.DhrithiError as err:
            print("rejected:", err.code)
```

For many events at once, `record_events` imports a whole batch in one transaction; see
[lesson 12](../learn/12-using-it-from-a-service.md).

## Next

- [Learn](../learn/01-what-dhrithi-is.md): thirteen short lessons.
- [Where this applies](../applications/agent-proves-its-task.md): worked situations with checked scripts.
- [Python API](../reference/python-api.md), [CLI](../reference/cli.md), [Reason codes](../reference/reason-codes.md).
