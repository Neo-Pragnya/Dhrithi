---
title: "JSON Schemas"
description: "The 35 JSON Schema files shipped in the wheel, how to read them, and where they say less than Dhrithi's own validators."
---

# JSON Schema files

The JSON Schema files let a program in any language check a record before it sends it to Dhrithi, or read
Dhrithi's output with ordinary tools. Inside Dhrithi, the Rust core is the validator of record; the schemas agree
with it on every case the tests try, and the list at the end of this page says where a schema says less. For why
the schemas are closed, see [lesson 3](../learn/03-a-document-on-the-wire.md#rule-2-the-schema-is-closed).

Every versioned record a third party produces or consumes ships as a Draft 2020-12 JSON Schema file in
the wheel (`dhrithi/schemas/`), with every object closed (`additionalProperties: false`). The file for
`dhrithi.obs-window/1` is `dhrithi-obs-window-v1.schema.json`.

```python
dhrithi.schema_names()                 # ('dhrithi.bind-request/1', ..., 'dhrithi.slo-window/1')
dhrithi.schema("dhrithi.reservation/1")  # parsed; "reservation/1" and "reservation" also work
dhrithi.schema_text("obs-window")        # the exact file text
```

```
dhrithi schema                        # list the records
dhrithi schema dhrithi.settlement/1   # print one schema
```

There are 35 of them. The contract schema lists its four required fields and allows nothing else:

<!-- console: data -->
```console
$ dhrithi schema | grep -c .
35
$ python -c "import dhrithi; s = dhrithi.schema('contract'); print(s['required'], s['additionalProperties'])"
['schema', 'subject', 'release_id', 'rules'] False
```

| Family | Records |
| --- | --- |
| Wire profile v1 (the specification's files, byte for byte) | `contract/1`, `receipt/1`, `decision/1` |
| Budget ledger | `reservation/1`, `settlement/1` |
| Provenance | `manifest/1`, `migration/1` |
| Observation windows | `obs-window/1` → `obs-projection/1`; `obs-events/1` → `obs-event-normalization/1`; `obs-series/1` → `obs-series-projection/1` |
| SLO evaluation | `slo-window/1` → `slo-window-result/1`; `slo-alert/1` → `slo-alert-result/1`; `slo-experiment/1` → `slo-experiment-result/1`; `slo-fixtures/1` → `slo-fixture-quality/1`; `slo-series/1` → `slo-series-result/1` |
| Capability binding | `bind-request/1` → `bind-result/1` |
| Regression cases | `regression-candidate/1` → `regression-case/1`; `case-evaluation/1` → `case-result/1`; `evaluation-manifest/1` → `evaluation-result/1`; `causal-check/1` → `causal-check-result/1`; `oracle-review/1` → `oracle-book/1` |

All names start with `dhrithi.`.

## The schemas and the core

The Rust core is the validator of record. For records Dhrithi reads, the tests check that the schema
and the core give the same answer on the accepted examples and on a set of negative controls (unknown
fields, missing fields, wrong types, wrong `schema` constants, values outside an enum or pattern). For
records Dhrithi writes, every output the tests produce validates against its schema. Mutated outputs
fail it.

A schema says less than the core in these places. Each schema's `description` names its own cases.

- **Rules across fields or records.** The core alone checks calendar-valid times, end after start,
  ordering, unique IDs within a list, digest joins (for example a case's input digest), and arithmetic
  between fields.
- **Whole-number floats.** JSON Schema counts `1.0` as an integer. The core's strict reader refuses
  every number with a fraction or exponent.
- **Trailing newline.** Python's `jsonschema` runs patterns with `re.search`, where `$` also matches
  before a final newline, so `"run-1\n"` passes an identifier pattern there. The core refuses it.
  ECMA-262 validators do not have this gap.
- **ASCII-only strings.** The wire profile refuses non-ASCII text everywhere. A schema enforces it only
  where a field has a pattern.
- **Oracle book bookkeeping.** The core also checks, on every entry of an oracle book, that each
  input digest and layer has one entry, revisions are numbered 1..n in order, each `oracle_id` names
  its entry's layer and revision, and each `oracle_sha256` is the content digest of its oracle.
- **Out-of-range values.** An exact ratio's numerator or denominator, and an observation-window
  delta, are `null` when they fall outside the safe-integer range.

`SloWindowResult.raw` in the Python API holds the window part of the result. The full
`dhrithi.slo-window-result/1` record is what the CLI (`dhrithi slo`) prints.
