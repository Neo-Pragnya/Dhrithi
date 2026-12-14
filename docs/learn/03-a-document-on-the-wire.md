---
title: "3. A document on the wire"
description: "What a Dhrithi record looks like when it travels between programs: the strict JSON profile, closed schemas, and what a schema version means."
---

# 3. A document on the wire

Two programs that must agree on a promise cannot share memory. One writes a document, the other reads it, maybe
days later, maybe in another language. "On the wire" means that written form. This lesson shows the rules a
Dhrithi document follows on the wire, and why each rule is there. Time: about 15 minutes.

You need: the install from [lesson 2](02-first-run.md). The script for this lesson is
[`examples/learn/03_wire.py`](../../examples/learn/03_wire.py).

## Three kinds of record, one field that says which

Every Dhrithi record is a JSON object with a `schema` field. The field names the record kind and its major
version, for example `dhrithi.contract/1`:

| `schema` | Written by | Says |
| --- | --- | --- |
| `dhrithi.contract/1` | The people who set the rule (compiled by `dhrithi compile`) | What is required |
| `dhrithi.receipt/1` | The runtime that runs the agent | What it claims to enforce, rule by rule |
| `dhrithi.decision/1` | The runtime, once per decision | What it decided for one action, and the numbers it used |

There are more record kinds for the budget ledger, manifests and signals (35 JSON Schema files in all); they
follow the same rules. [Lesson 1](01-what-dhrithi-is.md) explains how the three main records fit together.

## Rule 1: the JSON itself is strict

Before Dhrithi looks at any field, it reads the text with a **strict reader**. Ordinary JSON parsers accept
things that two programs can read differently. The strict reader refuses them, each with its own **reason code**:

| The text contains | Why it is refused | Reason code |
| --- | --- | --- |
| A key written twice, `{"limit": 3, "limit": 5}` | One parser keeps the first value, another the last | `duplicate_key` |
| A fraction or an exponent, `3.0` or `3e0` | Floating point is rounded differently in different languages | `float_not_allowed` |
| An integer beyond ±(2^53 − 1) | JavaScript and many JSON libraries lose precision there | `unsafe_integer` |
| A character outside ASCII, raw or as a `\u` escape | The same visible text can be different bytes | `non_ascii_string` |
| Objects or arrays nested more than 32 deep | A bound that keeps every reader safe | `nesting_too_deep` |
| More than 1 MiB in one record | Same | `input_too_large` |
| Anything that is not exactly one JSON value | Not JSON, or two documents run together | `invalid_json` |

An escape of an ASCII character, such as `\u0067` for `g`, is fine: it is the same text as the plain letter.

## Rule 2: the schema is closed

A **closed schema** lists every field a record may have. A field that is not listed is refused, not ignored.

Why refuse instead of ignore? Suppose a runtime writes `"enforcment_point"` (misspelled) in a receipt. A
permissive reader would skip the unknown field and fall back to a default. The receipt would then seem to claim
something its writer never said. Dhrithi refuses the record with `unknown_field` and the path of the field, so the
mistake is found where it was made.

A missing field is refused in the same way, with `missing_field`. So is a value of the wrong type
(`invalid_type`), a number outside its range (`out_of_range`), and a string that is not one of the allowed values
(`invalid_value`): a v1 contract rule may only say `"required_mode": "enforce"`, for example.

## Rule 3: the major version is read first

The `schema` field ends in a **major version**: `/1`. A later major version (`/2`) would mean the record's
meaning changed in a way an older reader cannot know. So a reader of version 1 refuses a version 2 record with
one issue, `unsupported_major`, and does not look at its fields. It never guesses.

## See all three rules run

The lesson's script reads a small document, then tries one refused document per rule:

<!-- example: learn/03_wire.py -->
```python
"""Lesson 3: a document on the wire.

Reads one small document under the wire profile, shows the refusals of the strict reader, and shows how a closed
schema and the schema version are checked. Run from the examples/learn/ folder.
"""

import dhrithi

# The strict reader accepts plain JSON objects and returns their keys sorted.
print("read:", dhrithi.loads_strict('{"b": 1, "a": [true, null, "text"]}'))

# Each of these breaks one rule of the wire profile. The reader refuses it with a reason code.
refused = {
    "a key written twice": '{"limit": 3, "limit": 5}',
    "a fraction": '{"limit": 3.0}',
    "an exponent": '{"limit": 3e0}',
    "an integer beyond 2^53 - 1": '{"limit": 9007199254740992}',
    "a raw non-ASCII character": '{"name": "café"}',
    "an escaped non-ASCII char": '{"name": "caf\\u00e9"}',
    "nesting deeper than 32": "[" * 33 + "]" * 33,
    "two values": '{"a": 1} {"b": 2}',
}
for label, text in refused.items():
    try:
        dhrithi.loads_strict(text)
    except dhrithi.ValidationError as err:
        print(f"{label:28} -> {err.code}")

# An escape of an ASCII character is fine: \u0067 is "g".
print("escaped ASCII:", dhrithi.loads_strict('{"name": "\\u0067uide"}'))

# The schema field names the record kind and its major version.
contract = {
    "schema": "dhrithi.contract/1",
    "subject": "guide-agent",
    "release_id": "guide-r7",
    "rules": [
        {
            "rule_id": "retrieval-attempt-ceiling",
            "source_id": "GUIDE-17@r7",
            "operation": "retrieve",
            "scope": "root_run",
            "unit": "reserved_attempts",
            "enforcement_point": "before_dispatch",
            "required_mode": "enforce",
            "limit_inclusive": 3,
        }
    ],
}
print("as written:", dhrithi.validate(contract).codes or "valid")

# The schema is closed: a field it does not list is refused, not ignored.
extra = dict(contract, owner="team-a")
report = dhrithi.validate(extra)
print("extra field:", report.codes, report.issues[0].path)

# A required field that is missing is refused too.
missing = {k: v for k, v in contract.items() if k != "release_id"}
report = dhrithi.validate(missing)
print("missing field:", report.codes, report.issues[0].path)

# A newer major version is refused with one issue; the reader does not guess what it means.
newer = dict(contract, schema="dhrithi.contract/2")
report = dhrithi.validate(newer)
print("newer major:", report.codes, "|", report.issues[0].message)
print("the report's schema is the record's own:", report.schema)

# The shipped JSON Schema says the same: every field listed, nothing else allowed.
shape = dhrithi.schema("contract")
print("required:", shape["required"])
print("additionalProperties:", shape["additionalProperties"])
```

What it prints:

<!-- expected: learn/03_wire.py -->
```text
read: {'a': [True, None, 'text'], 'b': 1}
a key written twice          -> duplicate_key
a fraction                   -> float_not_allowed
an exponent                  -> float_not_allowed
an integer beyond 2^53 - 1   -> unsafe_integer
a raw non-ASCII character    -> non_ascii_string
an escaped non-ASCII char    -> non_ascii_string
nesting deeper than 32       -> nesting_too_deep
two values                   -> invalid_json
escaped ASCII: {'name': 'guide'}
as written: valid
extra field: ('unknown_field',) $.owner
missing field: ('missing_field',) $.release_id
newer major: ('unsupported_major',) | schema "dhrithi.contract/2"; this reader supports "dhrithi.contract/1" only
the report's schema is the record's own: dhrithi.contract/2
required: ['schema', 'subject', 'release_id', 'rules']
additionalProperties: False
```

Reading the output:

- `read:` the strict reader returns a plain Python value, with the object keys sorted.
- The next eight lines are the refusals from the table above, one per rule of the profile.
- `escaped ASCII:` the `\u0067` escape became the letter `g`.
- `as written: valid` the contract with exactly its listed fields passes.
- `extra field:` adding `owner` gives `unknown_field` at `$.owner`.
- `missing field:` removing `release_id` gives `missing_field` at `$.release_id`.
- `newer major:` changing the schema to `dhrithi.contract/2` gives one `unsupported_major` issue. The message
  names both versions.
- `the report's schema is the record's own:` the report's `schema` field shows what arrived, `dhrithi.contract/2`
  (from 0.1.2; before, it showed the supported `dhrithi.contract/1`). The version this reader supports is in the
  issue's message.
- `required:` and `additionalProperties: False` come from the JSON Schema file that ships with the package. It
  says the same thing: these four fields are needed, and nothing else is allowed.

The JSON Schema files are there so other languages can check records too. Inside Dhrithi, the Rust core is the
authority, and the conformance suite checks that the two agree.

## What you learned

- Every record names its kind and major version in `schema`.
- The strict reader refuses JSON that two programs could read differently: repeated keys, fractions, large
  integers, non-ASCII text, deep nesting, oversized records.
- Schemas are closed: an unknown or missing field is refused, with a reason code and a path.
- A newer major version is refused, never guessed at.

Go deeper: [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md) (concept) and the
[wire profile](../reference/wire-profile.md) and [schemas](../reference/schemas.md) (reference).

**Next:** [4. The same bytes everywhere](04-the-same-bytes-everywhere.md): how one document gets one exact
spelling, and a digest anyone can recompute.
