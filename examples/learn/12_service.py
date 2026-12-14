"""Lesson 12: using Dhrithi from a service.

Handles records the way a service receives them: as bytes, many at a time. Shows batch validation, batch
coverage, a batch import, the difference between a negative result and an exception, and the size bound. Run from
the examples/learn/ folder.
"""

import json
from pathlib import Path

import dhrithi

DATA = Path("../data")
contract = (DATA / "contract.json").read_bytes()
receipt = (DATA / "receipt.json").read_bytes()
decision = (DATA / "decision.json").read_bytes()

# 1. Validate a batch of deliveries. One bad record does not stop the others; results keep input order.
checks = dhrithi.validate_many(
    [contract, receipt, b'{"schema": "dhrithi.receipt/1", "a": 1, "a": 2}']
)
for c in checks:
    print("validate_many:", c.valid, c.kind, c.codes, (c.sha256 or "")[:12])

# 2. Assess many receipts against one bundle: one deployment per receipt here.
summaries = dhrithi.assess_coverage_many(
    contract, [receipt, receipt], ["guide-canary-01", "guide-canary-02"]
)
print("assess_coverage_many:", [str(s.status) for s in summaries])

# 3. Import a batch of events in one store transaction. Repeats inside the batch count as redeliveries.
store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
changed = json.dumps(dict(json.loads(decision), time="2026-01-01T00:00:10Z")).encode()
batch = dhrithi.record_events(store, [decision, decision, changed, b"not json"])
print("record_events:", batch.statuses)
print("counts:", batch.counts())

# 4. A valid input with a bad outcome is a result. A malformed input is an exception with a code and issues.
report = dhrithi.assess_coverage(contract, receipt, "guide-canary-02")
print("negative result, no exception:", report.status)
try:
    dhrithi.assess_coverage(contract, b'{"schema": "dhrithi.receipt/1"}', "guide-canary-01")
except dhrithi.DhrithiError as err:
    print("exception:", type(err).__name__, err.code, "| issues:", len(err.issues))
    for issue in err.issues[:3]:
        print("  ", issue.code, issue.path)

# 5. A record is at most 1 MiB (1,048,576 bytes). A larger one is refused before it is parsed.
big = b'{"schema": "dhrithi.receipt/1", "producer": "' + b"x" * (1024 * 1024) + b'"}'
print("size", len(big), "->", dhrithi.validate(big).codes)
