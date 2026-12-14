---
title: "4. The same bytes everywhere"
description: "Canonical JSON and content digests: how one document gets exactly one spelling and a SHA-256 name that any program can recompute."
---

# 4. The same bytes everywhere

A receipt says which contract bundle it is about. It does not copy the bundle; it names it by its **digest**, a
64-character SHA-256. For that to work, every program must compute the same digest for the same document, even
when one program wrote it with spaces and sorted keys and another wrote it on one line in a different order. This
lesson shows how. Time: about 10 minutes.

You need: the install from [lesson 2](02-first-run.md). The script is
[`examples/learn/04_canonical.py`](../../examples/learn/04_canonical.py).

## One document, many spellings

JSON lets you write the same data in many ways. These two texts hold the same document:

```json
{
  "release_id": "guide-r7",
  "limit_inclusive": 3
}
```

```json
{"limit_inclusive":3,"release_id":"\u0067uide-r7"}
```

The keys are in a different order, the spacing differs, and the second writes the letter `g` as the escape
`\u0067`. A SHA-256 of the raw text would differ for each. So Dhrithi first rewrites a document into its
**canonical bytes**, one spelling chosen by fixed rules, and digests those.

![Two spellings of one document become the same canonical bytes and the same SHA-256; one changed value gives a different digest](../assets/figures/canonical-bytes.svg)

## The canonical rules

1. **Keys sorted** in every object, by their characters.
2. **No whitespace** between tokens.
3. **ASCII only**: characters are written plainly where they can be, and escaped only where JSON requires it
   (a quote, a backslash, a control character).
4. **Integers only**, within ±(2^53 − 1), so no number has two spellings. The strict reader from
   [lesson 3](03-a-document-on-the-wire.md) has already refused anything else.

These are the same bytes Python writes with
`json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))`. Any language that can sort keys and
write compact ASCII JSON can reproduce them.

The **content digest** is the lowercase hex SHA-256 of the canonical bytes.

## Try it on the command line

The walkthrough takes the compiled contract, squeezes out every space and newline, and digests both files. Then
it changes one value:

![dhrithi digest on contract.json, on a copy with every space removed (same sha256), and on a copy with guide-r8 (a different sha256)](../assets/flows/digest.svg)

You can run the first step yourself in the `examples/data/` folder:

<!-- console: data -->
```console
$ dhrithi digest contract.json
{
  "canonical": "{\"release_id\":\"guide-r7\",\"rules\":[{\"enforcement_point\":\"before_dispatch\",\"limit_inclusive\":3,\"operation\":\"retrieve\",\"required_mode\":\"enforce\",\"rule_id\":\"retrieval-attempt-ceiling\",\"scope\":\"root_run\",\"source_id\":\"GUIDE-17@r7\",\"unit\":\"reserved_attempts\"}],\"schema\":\"dhrithi.contract/1\",\"subject\":\"guide-agent\"}",
  "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
}
```

`canonical` is the document in its one spelling. `sha256` is its digest, the same
`259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7` that `dhrithi compile` printed as
`bundle_sha256` in lesson 2, and the same value written in `receipt.json`.

## The same in Python

<!-- example: learn/04_canonical.py -->
```python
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
```

What it prints:

<!-- expected: learn/04_canonical.py -->
```text
dict     {"limit_inclusive":3,"release_id":"guide-r7"}  40e6a167fca570d2...
text     {"limit_inclusive":3,"release_id":"guide-r7"}  40e6a167fca570d2...
escaped  {"limit_inclusive":3,"release_id":"guide-r7"}  40e6a167fca570d2...
same as json.dumps: True
same as sha256: True
guide-r8  bffe05fbd3e1d5d0...
contract.json on disk: 403 bytes; canonical: 308 bytes
contract.json digest:  259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
```

Reading the output:

- The first three lines are the three spellings. Each becomes the same canonical text and the same digest
  (shown to 16 characters).
- `same as json.dumps: True`: the canonical bytes are exactly what Python's `json` module writes with the
  settings above.
- `same as sha256: True`: the digest is plain SHA-256 of those bytes, as `hashlib` computes it.
- `guide-r8`: one changed value gives a completely different digest.
- `contract.json on disk`: the file in `examples/data/` is indented, so it is longer than its canonical form. Its
  digest is still the bundle's digest.

## Which function to use

| You have | Use | Returns |
| --- | --- | --- |
| A Python value (dict, list, …) | `dhrithi.canonical_bytes(obj)`, `dhrithi.content_digest(obj)` | Bytes; a hex string |
| JSON text as bytes, as it arrived | `dhrithi.canonicalize_bytes(data)` | `(canonical_bytes, sha256)` in one pass |
| Only the digest of JSON bytes | `dhrithi.digest_bytes(data)` | The hex string |
| A file on the command line | `dhrithi digest FILE` | `{canonical, sha256}` |

A `str` passed to `canonical_bytes` is treated as a JSON *string value*, not as JSON text. To digest JSON text,
pass it as `bytes`.

## What you learned

- A digest only works as a name if everyone computes it over the same bytes.
- Canonical bytes: sorted keys, no whitespace, ASCII, integers only.
- The content digest is the SHA-256 of the canonical bytes. Spacing, key order and escapes do not change it; a
  changed value does.

Go deeper: [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md).

**Next:** [5. Validating, and reading a reason code](05-validating-and-reason-codes.md).
