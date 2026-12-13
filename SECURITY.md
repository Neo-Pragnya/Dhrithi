# Security policy

## Reporting a vulnerability

Report privately through
[GitHub security advisories](https://github.com/Neo-Pragnya/Dhrithi/security/advisories/new), never in a public
issue. Include the Dhrithi version, a reproduction, the impact you see and a fix if you have one. We acknowledge
within five working days.

## Supported versions

Only the latest release on PyPI receives fixes.

## What's in scope

Dhrithi reads untrusted JSON and writes an evidence store, so these are in scope:

- the strict reader accepting something the v1 profile forbids, or crashing, hanging or using unbounded memory on
  any input (inputs are bounded: 1 MiB and depth 32 per record);
- a validator accepting a record its closed schema rejects, or two bindings disagreeing on canonical bytes;
- the store losing, overwriting or merging an event, accepting an event outside its pinned scope, or keeping a
  rejected payload (only the code and the raw SHA-256 are kept);
- anything in the published wheel or sdist that a package scanner should block.

## What Dhrithi promises

- No `unsafe` Rust in the core (`#![forbid(unsafe_code)]`), and no network access anywhere.
- The wheel has no Python runtime dependencies; SQLite is compiled in.
- Every release passes `make verify`, `make scan` (secrets, vulnerable dependencies, malicious-package heuristics)
  and the acceptance gate, and carries build provenance.

## What it does not promise

Dhrithi checks records; it does not enforce limits in a running agent and does not make release decisions. A
receipt is a claim by its producer, and the store does not authenticate producers.
