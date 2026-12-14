---
title: "Wire and canonical bytes"
description: "Why Dhrithi's JSON is stricter than JSON, how canonical bytes are defined, and what a content digest does and does not promise."
---

# Wire and canonical bytes

Dhrithi's records are meant to be written by one program and checked by another, possibly years later and in
another language. Two things make that work: a **wire profile** that removes every part of JSON two readers could
disagree on, and **canonical bytes** that give each document exactly one spelling, so its SHA-256 can serve as its
name. This page explains both and the reasoning behind each rule. For a hands-on start, see lessons
[3](../learn/03-a-document-on-the-wire.md) and [4](../learn/04-the-same-bytes-everywhere.md); for the exact field
lists, the [wire profile reference](../reference/wire-profile.md).

![Two spellings of one document become the same canonical bytes and the same SHA-256; one changed value gives a different digest](../assets/figures/canonical-bytes.svg)

## The problem with plain JSON

JSON is a good exchange format with a few gaps that matter when a document is evidence:

- **Duplicate keys** are allowed by the grammar. Readers differ on which value wins. A document could say
  `"limit": 3` to one reader and `"limit": 5` to another.
- **Numbers** have no fixed precision. `9007199254740993` is a different number in Python and in JavaScript, and
  `0.1 + 0.2` is spelled differently by different printers.
- **Text** can be written raw or escaped, and the same visible character can be different code points.
- **Size and depth** have no limit, so a reader can be made to use unbounded memory or stack.
- **Unknown fields** are usually ignored, so a misspelled field silently changes meaning.

Each rule of the profile closes one of these gaps.

## The wire profile

| Rule | Closes | Reason code |
| --- | --- | --- |
| One JSON value, nothing after it | Trailing data that one reader ignores and another rejects | `invalid_json` |
| Every key at most once per object | Readers disagreeing on which value wins | `duplicate_key` |
| Integers only, within ±(2^53 − 1) | Floating-point rounding; integers JavaScript cannot hold | `float_not_allowed`, `unsafe_integer` |
| ASCII only, raw or escaped | One visible text with several byte spellings | `non_ascii_string` |
| Depth at most 32 | Unbounded recursion in readers | `nesting_too_deep` |
| At most 1 MiB per record | Unbounded memory | `input_too_large` |
| Times as `YYYY-MM-DDTHH:MM:SSZ`, calendar-valid, UTC, whole seconds | Time zones, offsets and fractions of a second: one instant, many spellings | `invalid_time` |

The strict reader applies the first six rules before anything else looks at the document. The time rule belongs to
the fields that hold times.

Everything Dhrithi counts is a whole number (attempts, limits, sequence numbers), so refusing fractions costs
nothing. Identifiers are restricted further, to `^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$` (`invalid_identifier`), so
they can be used safely as keys, file names and log fields.

## Closed schemas and versions

On top of the profile, each record kind has a **closed schema**: every field it may contain, each with a type and
an allowed range or set of values. Anything else is refused. This is a deliberate trade: a closed schema makes
adding a field a new version, in exchange for the guarantee that a record never means something its writer did not
write.

The `schema` field carries the kind and the **major version** (`dhrithi.receipt/1`). It is read first, before any
other field. A reader of major 1 refuses major 2 with a single `unsupported_major` issue and no other findings.
This keeps two promises: a v2 record is never misreported as a broken v1 record, and a v1 reader never guesses
what a v2 field means.

## Canonical bytes

Given a document that passes the profile, its canonical bytes are:

1. object keys sorted by code point, at every level;
2. no whitespace outside strings;
3. strings in ASCII, with `\"`, `\\` and the short escapes `\n`, `\t` and so on where JSON requires an escape,
   and `\u00XX` for other control characters;
4. integers in plain decimal.

This is byte for byte what Python writes with
`json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))` for a document that passes the profile.
Because the profile has already removed floats, non-ASCII text and duplicate keys, the remaining choices are all
fixed, and any language can reproduce the same bytes.

## Content digests

The **content digest** is the lowercase hexadecimal SHA-256 of the canonical bytes. Dhrithi uses it as a name:

- a receipt names the bundle it is about by `bundle_sha256`;
- a decision event names the same bundle;
- an evidence store recognises a redelivered event by its key and the digest of its payload;
- a manifest names each JSON artifact by its digest, so a reformatted file still verifies.

What a digest promises: the same canonical bytes always give the same digest, and different canonical bytes give
different digests (SHA-256 collisions are not known to be feasible). What it does not promise: anything about who
wrote the document. A digest identifies; it does not sign. Manifest signatures are not part of v1.

## One pass over the bytes

When a record arrives as bytes, `canonicalize_bytes` and `digest_bytes` read, check and re-serialize it in one pass
without building a tree, and compute the SHA-256 only after the read succeeds. So a document with a duplicate key
is refused before any digest of it exists. The batch API uses the same pass for many records; see the
[batch API reference](../reference/batch-api.md).

## Limits of one record and of one document

The 1 MiB bound applies to a **record**: what `validate` checks, what an import accepts, and each input to
coverage. The general-purpose functions `loads_strict`, `canonical_bytes`, `content_digest`, `canonicalize_bytes`
and `digest_bytes` accept a JSON document up to 16 MiB, which is also the bound of one batch. A document between
the two bounds can be digested but is not a valid record.
