# ADR 0001: A Rust core from the first release

> **In plain words.** Every rule in Dhrithi is written once, in Rust, and every language binding calls that one
> implementation. Python only converts inputs and results. The reason is correctness, not speed: the strict JSON
> reader, the canonical bytes behind every digest, and the store's behaviour under many threads and processes must be
> identical everywhere. The cost was measured and stated: in 0.1.0, one call from Python was slower than the
> pure-Python reference functions. The original decision follows unchanged; the note below says what is true now.

> **Status since 0.1.1 (released 2026-12-14).** The decision stands. Two things have changed since it was written:
>
> - The bytes and batch entry points cross into Rust once per call or per batch, and they are faster than the
>   reference: for example 7.0x for bytes to a validated digest in a batch, 35.5x for decision validation in a batch,
>   2.5x for coverage in a batch and 4.0x for an in-memory batch import (the summary in `benchmarks/README.md`, from
>   `benchmarks/ledger-RESULTS.md`).
> - From 0.1.1, one `assess_coverage` call hands its report from the core to Python as tuples, not as JSON text that
>   Python parses again. A single coverage call is still slower than the reference: 7.24 µs (0.68x) on the 1-rule
>   fixture and 2,661.8 µs (0.74x) on the 1000-rule bundle (`benchmarks/RESULTS.md`). Importing 10,000 events one
>   call at a time from Python objects is 0.63x.
>
> The "0.2× to 0.4×" in the Consequences below describes the 0.1.0 measurements. The current tables, slower rows
> included, are in [`benchmarks/README.md`](../../benchmarks/README.md) and quoted in
> [Evidence lesson 9](../evidence/09-many-at-once.md).

- **Status**: accepted (0.1.0)
- **Date**: 2026-12-13

## Context

The house default for a new package is to start in pure Python and move hot paths later. Dhrithi is different in
three ways:

1. **The reader is the product.** The v1 profile forbids duplicate keys, binary floats, non-ASCII strings and
   integers outside ±(2^53 − 1). Python's `json` module accepts all four by default and needs hooks to reject
   them; each binding written that way would be a separate reader that can drift.
2. **More bindings will follow.** A digest-addressed bundle is only useful if every consumer produces the same
   canonical bytes. One implementation behind every binding removes a class of disagreement that a test suite
   can only sample.
3. **The store must be correct under concurrency.** Idempotent import across threads and processes is easier
   to hold with one transactional core than with a per-binding store.

## Decision

All rules live in `crates/dhrithi-core`, a pure Rust library with `#![forbid(unsafe_code)]` and three
dependencies (`sha2`, `thiserror`, `rusqlite` with bundled SQLite). `crates/dhrithi-python` is a PyO3 abi3
extension (`dhrithi._native`) that only moves JSON text across the boundary and releases the GIL while the core
works. The Python package (`python/dhrithi`) converts results to typed dataclasses and errors to exceptions; it
contains no rule.

The boundary is **JSON text with an envelope** (`{"ok": true, "result": …}` or `{"ok": false, "error": …}`),
not Python objects. This keeps the bridge small and identical for future bindings, at a measured cost (below).

## Consequences

- One wheel per platform covers CPython 3.11 and later (abi3). Release builds need a Rust toolchain; Linux wheels
  are cross-built for manylinux2014 with zig, and SQLite is linked statically.
- `make verify` runs Rust gates (fmt, clippy `-D warnings`, tests, `cargo deny`) alongside the Python ones.
- **Speed is not the reason.** `benchmarks/RESULTS.md` shows that through the Python API Dhrithi is slower
  than the specification's pure-Python reference functions for every compared operation at these sizes (0.2× to
  0.4×); the JSON round trip costs more than the work. The core alone is a little faster on the one-rule fixture and
  slower on the 1000-rule bundle and the 10,000-event import (it also runs the strict reader and full validation).
  No speed claim is made for 0.1.0; a lower-copy boundary is possible later if a consumer needs it.
- Contributors need Rust to change behaviour; documentation and Python-side typing changes do not.

## Alternatives considered

- **Pure Python first, Rust later.** Rejected: the reader and canonical form would have to be rewritten and
  re-proven at the moment other bindings depend on them.
- **Python objects across the boundary.** Rejected for 0.1.0: more bridge code per binding, and the strict reader
  would have to run on text anyway.
