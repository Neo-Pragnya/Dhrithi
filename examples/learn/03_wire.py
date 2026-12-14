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
