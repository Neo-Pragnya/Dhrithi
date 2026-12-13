# Getting started

```bash
pip install dhrithi        # CPython 3.11+, no runtime dependencies
dhrithi --version
```

## 1. Compile a requirement

`requirements.json`:

```json
{
  "subject": "guide-agent",
  "sources": [{"id": "GUIDE-17", "revision": "r7"}],
  "obligations": [{
    "rule_id": "retrieval-attempt-ceiling", "source": "GUIDE-17", "operation": "retrieve",
    "scope": "root_run", "unit": "reserved_attempts", "enforcement_point": "before_dispatch",
    "mode": "enforce", "bound": {"comparison": "<=", "limit": 3}
  }]
}
```

```bash
dhrithi compile requirements.json --release guide-r7 --out contract.json
dhrithi digest contract.json     # sha256 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
```

## 2. Check a runtime's receipt

A runtime adapter writes a receipt naming that digest (see the [wire profile](../reference/wire-profile.md)):

```bash
dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01
```

```json
{
  "status": "supported",
  "preventive": {"covered": 1, "total": 1},
  "observational": {"covered": 0, "total": 1},
  "evidence": {"supported": "claimed_by_receipt", "exercised": "not_assessed", "complete": "not_assessed"},
  "...": "..."
}
```

The receipt is a claim. Add `--events decisions.json` to count decision events per rule (`exercised`).

## 3. Admit or reject

```python
import dhrithi

dhrithi.evaluate_admission(current=2, increment=1, limit_inclusive=3).action
# AdmissionAction.ADMIT_BEFORE_DISPATCH  (2 + 1 <= 3)
dhrithi.evaluate_admission(current=3, increment=1, limit_inclusive=3).admitted
# False
```

## 4. Keep the evidence

```python
import json, dhrithi

bundle = json.load(open("contract.json"))
with dhrithi.EvidenceStore.open("evidence.db", tenant="acme") as store:
    for line in open("decisions.jsonl", encoding="utf-8"):
        try:
            outcome = dhrithi.record_event(store, line, bundle=bundle)
            print(outcome.status, outcome.receipt.sequence)   # accepted / duplicate / conflict
        except dhrithi.DhrithiError as err:
            print("rejected:", err.code)                        # also kept in store.rejections()
```

## 5. Aggregate hard checks

```python
v = dhrithi.aggregate_verdict(["pass", {"check_id": "coverage", "status": "unknown"}])
v.status, v.missing     # (VerdictStatus.INCONCLUSIVE, ('coverage',))
```

What to do with an inconclusive or failed verdict is your release policy; Dhrithi does not decide it.
