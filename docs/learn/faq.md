---
title: "FAQ"
description: "Short answers to the questions newcomers ask most, each with a link to the page that explains it."
---

# Frequently asked questions

### Does Dhrithi stop an agent from making a call?

No. Dhrithi checks records. The runtime that runs the agent decides whether to send a call. Dhrithi gives it an
exact rule to decide with (admission, [lesson 7](07-decisions-and-verdicts.md)) and a ledger that keeps the true
count for a run ([lesson 9](09-spending-within-a-budget.md)), and then checks the receipts and decision events the
runtime writes.

### Is a `supported` coverage report proof that the rules are enforced?

No. It means the runtime's receipt *claims* every rule as required. The report says so in its `evidence` field
(`supported: claimed_by_receipt`). Decision events add how often each rule was actually applied. Whether every call
went through the check is never assessed. See [lesson 6](06-obligations-and-coverage.md#what-coverage-does-not-tell-you).

### Do I need Rust to use it?

No. `pip install dhrithi` installs a wheel that carries the compiled core. You need Python 3.11 or newer. Dhrithi
has no other runtime dependencies.

### Does it need a network connection or a server?

No. Everything runs in your process. The evidence store is in memory or a local SQLite file, and `verify` reads
only the folder it is given.

### Can a program in another language write records Dhrithi accepts?

Yes. Records are JSON with a few extra rules ([lesson 3](03-a-document-on-the-wire.md)), and every record kind has
a JSON Schema file (`dhrithi schema NAME` prints one). Digests are SHA-256 of canonical bytes, which any language
can produce ([lesson 4](04-the-same-bytes-everywhere.md)).

### Why are numbers like `3.0` refused?

Floating-point numbers are rounded differently by different languages, so `3.0` can have more than one spelling and
more than one digest. Dhrithi's counts and limits are whole numbers, so only integers are allowed.

### Why is an unknown field an error instead of being ignored?

An ignored field can silently change what a record seems to say: a misspelled field name falls back to a default
its writer never meant. Refusing it finds the mistake where it was made. See
[lesson 3](03-a-document-on-the-wire.md#rule-2-the-schema-is-closed).

### What does `null` mean in a result?

*Not assessed* or *unknown*. It never means zero. For example, `exercised: null` means no decision events were
given, not that a rule was never applied.

### Will reason codes change between releases?

A code is never renamed or reused with another meaning. Messages are for people and may be worded better in a later
release, so programs should branch on the code, not the message.

### What happens if I give it a record from a newer version?

A record whose `schema` names another major version is refused with `unsupported_major`. A reader never guesses at
the meaning of a version it does not know.

### Is it fast?

Batch calls are faster than the pure-Python reference in the committed benchmarks, and so are some single calls
(a digest, one observation window). One coverage call, from bytes or from Python objects, and importing events one
call at a time from Python objects are slower. [Lesson 12](12-using-it-from-a-service.md#how-fast) has the measured numbers,
including the slower rows.

### How do I keep events safely on disk?

Open the store with `EvidenceStore.open(path, tenant, deployment)`. Every import is one SQLite transaction, with
SQLite's `synchronous=FULL` by default. See the [batch API reference](../reference/batch-api.md#durability).

### Is it ready for production use?

The package is alpha: every acceptance criterion of the specification has a passing named test
([traceability](../traceability.md)), and some questions are still open ([open questions](../open-questions.md)).
None of the examples describes a production system; they are synthetic executed fixtures.

### Where do I report a problem?

On the project's [GitHub issues](https://github.com/Neo-Pragnya/Dhrithi/issues).
