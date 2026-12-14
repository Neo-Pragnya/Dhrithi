"""Many at once: import six deliveries in one call, digest and validate a batch, and see one bad record kept apart.

The deliveries are raw JSON bytes, as a queue would hand them over: the synthetic decision event, the same bytes
again, a changed copy, a second event, a copy with a duplicate key, and bytes that are not UTF-8 text.
Every answer equals what the single-record functions give for the same input.
"""

import json
from pathlib import Path

import dhrithi

raw = Path("data/decision.json").read_bytes()
resent = Path("data/decision-resent.json").read_bytes()
event = json.loads(raw)
second = json.dumps(dict(event, event_id="evt-005", action_id="action-005")).encode("ascii")
duplicate_key = raw.replace(b'"current": 3,', b'"current": 3,\n  "current": 2,')
not_text = b"\xff\xfe"

deliveries = [raw, raw, resent, second, duplicate_key, not_text]

store = dhrithi.EvidenceStore.memory("acme")
batch = dhrithi.record_events(store, deliveries)
print("statuses:", list(batch.statuses))
print("counts:", batch.counts())
print("item 1:", batch[1].status, "| sequence", batch[1].receipt.sequence)
print("item 4:", type(batch[4]).__name__, batch[4].code)
print("item 5:", type(batch[5]).__name__, batch[5].code)
print(
    "stored:",
    len(store.events()),
    "| conflicts:",
    len(store.conflicts()),
    "| rejections:",
    len(store.rejections()),
)
print()

digests = dhrithi.digest_many([raw, duplicate_key, second])
for d in digests:
    print("digest:", d if isinstance(d, str) else f"{type(d).__name__} {d.code}")
print("same as content_digest:", digests[0] == dhrithi.content_digest(event))
print()

for check in dhrithi.validate_many([raw, duplicate_key]):
    print("check:", check.valid, check.kind, check.sha256, list(check.codes))
