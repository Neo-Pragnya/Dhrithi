"""Lesson 4: the same bytes everywhere.

Writes one document three different ways, shows that all three have the same canonical bytes and digest, checks
the rule against Python's own json module, and shows that one changed value changes the digest. Run from the
examples/learn/ folder.
"""

import hashlib
import json
from pathlib import Path

import dhrithi

# 1. A Python dict, keys in one order.
as_dict = {"release_id": "guide-r7", "limit_inclusive": 3}
# 2. JSON text with spaces, newlines and the keys in the other order.
as_text = b'{\n  "limit_inclusive": 3,\n  "release_id": "guide-r7"\n}\n'
# 3. JSON text with a \u escape for the letter g.
as_escaped = b'{"limit_inclusive":3,"release_id":"\\u0067uide-r7"}'

for label, doc in (("dict", as_dict), ("text", as_text), ("escaped", as_escaped)):
    print(
        f"{label:8} {dhrithi.canonical_bytes(doc).decode('ascii')}  {dhrithi.content_digest(doc)[:16]}..."
    )

# The canonical form is what Python writes with these exact settings, so any language can reproduce it.
python_form = json.dumps(as_dict, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode(
    "ascii"
)
print("same as json.dumps:", python_form == dhrithi.canonical_bytes(as_dict))
print("same as sha256:", hashlib.sha256(python_form).hexdigest() == dhrithi.content_digest(as_dict))

# One changed value: a different digest.
changed = dict(as_dict, release_id="guide-r8")
print("guide-r8 ", dhrithi.content_digest(changed)[:16] + "...")

# A bundle's name is the digest of its canonical bytes. The file on disk is indented; the digest does not care.
contract_text = Path("../data/contract.json").read_bytes()
canon, digest = dhrithi.canonicalize_bytes(contract_text)
print("contract.json on disk:", len(contract_text), "bytes; canonical:", len(canon), "bytes")
print("contract.json digest: ", digest)
