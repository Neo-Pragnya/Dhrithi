---
title: "Wire profile v1"
description: "The exact rules of Dhrithi's JSON: the strict profile, canonical bytes, the content digest, and the fields of the three v1 records."
---

# Wire profile v1

This page is the exact definition of what a Dhrithi record looks like on the wire. For the reasoning behind each
rule, read [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md); for a hands-on start, lessons
[3](../learn/03-a-document-on-the-wire.md) and [4](../learn/04-the-same-bytes-everywhere.md).

## JSON profile

Every Dhrithi record is JSON with these extra rules, enforced by the strict reader before any schema check:

| Rule | Refused with |
| --- | --- |
| Exactly one JSON value | `invalid_json` |
| No duplicate keys in any object | `duplicate_key` |
| No fractions or exponents: integers only | `float_not_allowed` |
| Integers within ±(2^53 − 1) | `unsafe_integer` |
| ASCII only, in keys and strings, raw or `\u`-escaped (an escape must also name an ASCII character) | `non_ascii_string` |
| Nesting depth at most 32 | `nesting_too_deep` |
| At most 1 MiB (1,048,576 bytes) per record | `input_too_large` |
| Times are `YYYY-MM-DDTHH:MM:SSZ`: calendar-valid, UTC, whole seconds, no offsets | `invalid_time` |

The 1 MiB bound is the bound of a **record**: what `validate` checks, what an import accepts, and each input to
coverage. The general-purpose functions `loads_strict`, `canonical_bytes`, `content_digest`, `canonicalize_bytes`
and `digest_bytes` read a JSON document up to 16 MiB, the same bound as one batch.

The two bounds are the design ([open question 21](../open-questions.md#21-two-size-bounds-are-the-design),
decided in 0.1.2). A record is one contract, receipt or decision, and none needs more than 1 MiB, so every
function that accepts or judges a record refuses a larger one with `input_too_large` before reading further. The
general-purpose functions read and digest any profile JSON document, not only records, and they must be able to
read one whole batch (a JSON array of records, for example a file of decision events before it is split), so they
accept up to 16 MiB. Reading a document with `loads_strict` therefore does not make it an acceptable record:
`validate` still refuses it if it is over 1 MiB. For example `dhrithi.loads_strict(b" " * (2 * 1024 * 1024) +
b"{}")` returns `{}`, while `validate` of the same bytes reports `input_too_large`.

**Canonical bytes**: keys sorted, no whitespace, ASCII escapes (the same bytes as Python's
`json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))`). The **content digest** is the
lowercase hex SHA-256 of the canonical bytes. The fixture contract below digests to
`259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7`.

![Two spellings of one document become the same canonical bytes and the same SHA-256; one changed value gives a different digest](../assets/figures/canonical-bytes.svg)

Check it with the command line, in the repository's `examples/data/` folder:

<!-- console: data -->
```console
$ dhrithi digest contract.json
{
  "canonical": "{\"release_id\":\"guide-r7\",\"rules\":[{\"enforcement_point\":\"before_dispatch\",\"limit_inclusive\":3,\"operation\":\"retrieve\",\"required_mode\":\"enforce\",\"rule_id\":\"retrieval-attempt-ceiling\",\"scope\":\"root_run\",\"source_id\":\"GUIDE-17@r7\",\"unit\":\"reserved_attempts\"}],\"schema\":\"dhrithi.contract/1\",\"subject\":\"guide-agent\"}",
  "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
}
```

## Records

Schemas are closed (no extra fields) and the JSON Schema (Draft 2020-12) files ship in the wheel under
`dhrithi/schemas/`. The Rust validators are the authority; the conformance suite cross-checks them against the
schemas.

### `dhrithi.contract/1`

`schema`, `subject`, `release_id`, `rules` (non-empty, unique `rule_id`). Each rule: `rule_id`, `source_id`
(`id@revision`), `operation`, `scope` (`root_run`), `unit` (`reserved_attempts`), `enforcement_point`
(`before_dispatch`), `required_mode` (`enforce`), `limit_inclusive` (≥ 0).

```json
{"schema": "dhrithi.contract/1", "subject": "guide-agent", "release_id": "guide-r7",
 "rules": [{"rule_id": "retrieval-attempt-ceiling", "source_id": "GUIDE-17@r7", "operation": "retrieve",
            "scope": "root_run", "unit": "reserved_attempts", "enforcement_point": "before_dispatch",
            "required_mode": "enforce", "limit_inclusive": 3}]}
```

### `dhrithi.receipt/1`

`schema`, `producer`, `deployment_id`, `subject`, `release_id`, `bundle_sha256`, `coverage` (non-empty, unique
`rule_id`). Each claim: `rule_id`, `operation`, `scope` (`root_run` | `worker`), `unit` (`reserved_attempts` |
`completed_calls`), `enforcement_point` (`before_dispatch` | `after_dispatch` | `after_export`), `mode`
(`enforce` | `observe` | `unsupported`). The receipt may name more values than a v1 contract can require, so a
runtime can say honestly what it does.

### `dhrithi.decision/1`

`schema`, `producer`, `deployment_id`, `subject`, `release_id`, `bundle_sha256`, `event_id`, `run_id`,
`trace_id`, `rule_id`, `time`, `action_id`, `operation`, `scope`, `unit`, `enforcement_point`, `current` (≥ 0),
`requested_increment` (≥ 1), `limit_inclusive` (≥ 0), `action` (`admit_before_dispatch` |
`reject_before_dispatch`). The action must agree with `current + requested_increment <= limit_inclusive`.

## Versions

The schema major is read first. A record whose `schema` names another major (for example
`dhrithi.receipt/2`) is refused with a single `unsupported_major` issue. Readers of a later major will decide
how to read v1; v1 readers never guess at a later one. The report's `schema` field then holds the version this
reader supports (`dhrithi.receipt/1`), not the one the record names; the issue's message names both.
