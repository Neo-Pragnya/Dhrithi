# CLI

`dhrithi <command> …` (also `python -m dhrithi`). Every command prints JSON to standard output. A file argument
of `-` reads standard input.

| Exit | Meaning |
| --- | --- |
| 0 | OK: valid, supported, admitted, accepted or duplicate, pass |
| 1 | A negative answer: invalid record, insufficient coverage or identity mismatch, incompatible target, rejected admission, a conflicting or rejected event, a failed verdict |
| 2 | Input error: unreadable file, not JSON, wrong arguments (the error envelope is printed) |
| 3 | Inconclusive verdict |

| Command | Does |
| --- | --- |
| `dhrithi validate FILE [--kind contract\|receipt\|decision]` | Validate a v1 record; prints the report. Content that is not profile JSON (including text that is not JSON at all) is an invalid record, exit 1; an unreadable file is exit 2 |
| `dhrithi digest FILE` | Canonical bytes and SHA-256 of a JSON document |
| `dhrithi compile REQUIREMENTS --release RELEASE_ID [--out FILE]` | Compile a requirement set; prints `{bundle, bundle_sha256}`, and `--out` writes the bare bundle |
| `dhrithi target --bundle FILE --target FILE` | Compare a bundle with a target's declared capabilities |
| `dhrithi coverage --bundle FILE --receipt FILE --deployment ID [--events FILE]` | Assess a receipt (events: a JSON array of decisions) |
| `dhrithi import FILE… --tenant T [--deployment ID] [--store PATH] [--bundle FILE]` | Import decision events; in memory unless `--store` is given |
| `dhrithi admission --current N --increment N --limit N` | Evaluate the inclusive admission boundary |
| `dhrithi verdict FILE` | Aggregate `{"mandatory": […], "advisory": […]}` |
| `dhrithi conformance-adapter` | Answer one specification-runner request on standard input |
| `dhrithi --version` | Print `dhrithi <version>` |

Example:

```console
$ dhrithi admission --current 2 --increment 1 --limit 2
{
  "action": "reject_before_dispatch",
  "admitted": false,
  "current": 2,
  "increment": 1,
  "limit_inclusive": 2,
  "used_after": 2
}
$ echo $?
1
```

## Budget ledger and evidence commands

| Command | Does | Exit |
| --- | --- | --- |
| `dhrithi budget reserve FILE --store PATH --tenant T [--deployment ID]` | Reserve one attempt from a `dhrithi.reservation/1` request | 0 admitted (or a replay of an admission), 1 otherwise |
| `dhrithi budget observe FILE --store PATH --tenant T [--deployment ID]` | Record a `dhrithi.settlement/1` observation | 0 recorded or duplicate, 1 otherwise |
| `dhrithi budget grant-epoch --run ID --lease ID --store PATH --tenant T` | Grant the next fencing epoch of a lease | 0 |
| `dhrithi budget state --run ID --store PATH --tenant T` | Ledger rows, reservations and audit log of a run | 0 |
| `dhrithi verify DIR_OR_MANIFEST` | Verify an evidence manifest offline | 0 verified, 1 conflict or invalid, 3 missing evidence, 2 bad manifest |
| `dhrithi diff OLD NEW [--migration FILE]` | Semantic diff of two bundles | 0 unchanged, revised or migrated; 1 migration required |

See [Budget ledger](budget-ledger.md) and [Evidence manifest and offline verifier](provenance.md).

## Observation, SLO, binding and regression commands

Each command reads one request file and chooses the operation from its `schema`. A schema from another
family is an input error (exit 2).

| Command | Accepts | Exit 1 | Exit 3 |
| --- | --- | --- | --- |
| `dhrithi obs FILE` | `dhrithi.obs-window/1`, `dhrithi.obs-events/1`, `dhrithi.obs-series/1` | — | `unknown`, `incomplete`, `stale`, `zero_traffic`, unusable events |
| `dhrithi slo FILE` | `dhrithi.slo-window/1`, `-alert/1`, `-experiment/1`, `-fixtures/1`, `-series/1` | `definition_mismatch`, `firing`, `aborted`, fixtures `fail` | `insufficient_traffic`, `incomplete`, `inconclusive` |
| `dhrithi bind FILE` | `dhrithi.bind-request/1` | a `rejected` binding | an `unresolved` binding |
| `dhrithi regress FILE [--book BOOK]` | `dhrithi.regression-candidate/1`, `case-evaluation/1`, `oracle-review/1` (needs `--book`, rewrites it), `evaluation-manifest/1`, `causal-check/1` | `fail`, `refused`, an expectation that does not hold | `inconclusive` |

See [observation windows](observation-windows.md), [SLO evaluation](slo.md),
[capability binding](capability-binding.md) and [regression cases](regression-cases.md).

## Schemas

| Command | Does | Exit |
| --- | --- | --- |
| `dhrithi schema` | List the records that have a shipped JSON Schema | 0 |
| `dhrithi schema NAME` | Print one schema (`dhrithi.obs-window/1`, `obs-window/1` or `obs-window`) | 0, or 2 for an unknown name |
