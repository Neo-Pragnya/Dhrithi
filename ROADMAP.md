# Roadmap

## Now: 0.1.0 (Stage A)

| Packet | What ships |
| --- | --- |
| Wire profile | Strict reader, canonical digest, closed v1 validators for contract, receipt and decision |
| DHR-COMPILE | Requirement set → contract bundle; target compatibility (AC01–AC03) |
| DHR-WIRE | Receipt coverage, idempotent decision import, rejections log (AC01–AC03) |
| DHR-BUDGET | The inclusive admission boundary only (the admission part of AC01) |
| INT-QUALITY | Hard-gate verdict aggregation (AC01–AC03) |

## Next: Stage B

| Packet | What it adds | Where it slots in |
| --- | --- | --- |
| DHR-BUDGET (AC01 rest, AC02–AC04) | Atomic reservations against a scope, release on completion, exhaustion and concurrent reservers | A `reservations` table as migration 2 of the SQLite store; a `Reservations` trait beside `EvidenceStore` |
| Evidence ledger | Append-only, hash-chained evidence entries and replay | New tables as later migrations; the `sequence` column already orders events |
| Release gating | Feed verdicts and coverage into a consumer's release decision | Builds on `verdict` and `coverage`; the decision stays with the consumer |
| Batch import | Many events per transaction | A second entry point on the store trait; the per-event semantics stay |

INT-QUALITY-AC04 belongs to another package and is not planned here.

Nothing here is promised until it's released.
