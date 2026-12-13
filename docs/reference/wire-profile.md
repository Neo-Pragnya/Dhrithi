# Wire profile v1

## JSON profile

Every Dhrithi record is JSON with these extra rules, enforced by the strict reader before any schema check:

- no duplicate keys; no fractions or exponents (integers only, within ±(2^53 − 1));
- ASCII only, in keys and strings, raw or `\u`-escaped;
- at most 1 MiB and nesting depth 32 per record;
- times are `YYYY-MM-DDTHH:MM:SSZ`: calendar-valid, UTC, whole seconds, no offsets.

**Canonical bytes**: keys sorted, no whitespace, ASCII escapes (the same bytes as Python's
`json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))`). The **content digest** is the
lowercase hex SHA-256 of the canonical bytes. The fixture contract below digests to
`259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7`.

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
how to read v1; v1 readers never guess at a later one.
