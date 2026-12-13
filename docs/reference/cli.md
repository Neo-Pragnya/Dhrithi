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
| `dhrithi validate FILE [--kind contract\|receipt\|decision]` | Validate a v1 record; prints the report |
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
