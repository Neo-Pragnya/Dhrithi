# Where this applies: Dhrithi inside Ananke Plexus

[Ananke Plexus](https://neo-pragnya.github.io/Ananke-Plexus/) is a control plane for building and releasing agents.
From version 0.3.47 it can call Dhrithi for you: it imports the decision events a runtime emitted, checks a
release's contract against what the runtime can enforce, and keeps a sealed record that can be verified later,
offline. You do not write any Python: Plexus reads the same documents that `dhrithi` reads.

This page shows the three commands that use Dhrithi and what Plexus adds around them. The output below was
produced with `ananke-plexus 0.3.47` and `dhrithi 0.1.1` installed from PyPI. The input files are synthetic. Run
again with `dhrithi 0.1.2`, every output on this page is the same except `record_sha256`, because a record pins the
versions of the packages that wrote it.

## Install

```bash
pip install "ananke-plexus[tensegrity]"
```

`[tensegrity]` adds Dhrithi and [SAMYA](https://neo-pragnya.github.io/SAMYA/), which the worked example uses
together. `pip install "ananke-plexus[dhrithi]"` adds Dhrithi alone. To check what Plexus can see:

```bash
ananke tensegrity doctor
```

The example files are in the Plexus repository, in
[`examples/tensegrity/data/`](https://github.com/Neo-Pragnya/Ananke-Plexus/tree/main/examples/tensegrity/data).

## 1. Import the decisions a runtime made

`data/decision.json` is one `dhrithi.decision/1` event: a runtime refused a fourth retrieval attempt because the
contract allows three.

```bash
ananke tensegrity import-decisions --events data/decision.json --run-id guide-run-1
```

```text
✓ 1 decision(s) imported into run 'guide-run-1'
┏━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Field       ┃ Value                                                            ┃
┡━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ accepted    │ 1                                                                │
│ duplicate   │ 0                                                                │
│ conflict    │ 0                                                                │
│ rejected    │ 0                                                                │
│ policy_hash │ 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7 │
│ losses      │ 0                                                                │
│ trace       │ .ananke/traces/guide-run-1.json                                  │
└─────────────┴──────────────────────────────────────────────────────────────────┘
```

Each delivery goes through Dhrithi's own event recorder, so `accepted`, `duplicate` and `conflict` mean exactly
what they mean in [the same message twice](../evidence/01-the-same-message-twice.md). Plexus adds two things:

- Each accepted event becomes a span in a Plexus trace. The span keeps the event's identity (producer, event id
  and payload digest), so it can always be traced back to the event.
- Nothing is dropped silently. A changed copy of an event already seen is reported as a conflict and written
  down as a loss; the first copy stays as it was.

## 2. Record a release

`ananke tensegrity record` compiles the requirements into a contract bundle, asks Dhrithi whether the runtime's
capability receipt covers every obligation, grades the recorded run, and writes one sealed record.

```bash
ananke tensegrity record \
  --release-id guide-r7 --deployment-id guide-canary-01 --requirement-id GUIDE-17 \
  --requirements data/requirements.json --receipt data/receipt.json --decision data/decision.json \
  --model data/model.json --scenario data/scenario-r7.json \
  --trace data/traces/recovered.json --case data/candidates/recovered.json \
  --run-id run-recovered
```

```text
✓ release guide-r7 at guide-canary-01: PASS
┏━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Field         ┃ Value                                                             ┃
┡━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ authority     │ supported                                                         │
│ feasibility   │ partial                                                           │
│ outcome       │ pass                                                              │
│ gate          │ PASS                                                              │
│ failed        │ -                                                                 │
│ missing       │ -                                                                 │
│ record_sha256 │ 8cae5239daa02457f49a26287cca4c103f189585a53c96655329c840469079b3  │
│ record        │ .ananke/tensegrity/records/guide-r7/guide-canary-01/run-recovered │
└───────────────┴───────────────────────────────────────────────────────────────────┘
```

- **`authority` supported** is Dhrithi's coverage status, word for word ([obligations and
  coverage](../learn/06-obligations-and-coverage.md)).
- **`gate` PASS** is Dhrithi's verdict over the named mandatory checks ([decisions and
  verdicts](../learn/07-decisions-and-verdicts.md)). A missing mandatory check gives `REVIEW`, never a pass.
- **`feasibility`** comes from SAMYA and is never one of the gate's checks.
- **`record_sha256`** will be different on your machine: the seal also covers a digest of the installed package
  files, which differs by platform. Compare two records by their input and outcome digests.

## 3. Verify it later

```bash
ananke tensegrity verify .ananke/tensegrity/records/guide-r7/guide-canary-01/run-recovered
```

```text
✓ .ananke/tensegrity/records/guide-r7/guide-canary-01/run-recovered: verified
┏━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━┓
┃ Field         ┃ Value           ┃
┡━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━┩
│ release_id    │ guide-r7        │
│ deployment_id │ guide-canary-01 │
│ record seal   │ verified        │
│ dhrithi       │ verified        │
│ samya         │ verified        │
│ findings      │ -               │
└───────────────┴─────────────────┘
```

The `dhrithi` row is the result of Dhrithi's manifest verifier ([proving it
later](../learn/10-proving-it-later.md)), run over the files the record pins. Its statuses and findings are shown
without change: a changed bundle gives `integrity_conflict`, a missing one `missing_evidence`. From dhrithi 0.1.2,
a record whose receipt names a bundle of another release or subject also gives `integrity_conflict`, with Dhrithi's
`identity_mismatch` finding ([open question 20](../open-questions.md#20-verify-checks-release-and-subject)). With
dhrithi 0.1.1 such a record verified, and the release itself was already blocked when it was recorded (its
`authority` is `identity_mismatch`).

`ananke tensegrity verify --decision data/decision.json` starts from an event instead of a folder: it finds every
record of the bundle and deployment the event names and checks each one. An event from an old deployment is
therefore checked against its own bundle, not against whatever was released after it.

## Next

- The full worked example, from `pip install` to a verified record:
  [Using SAMYA and Dhrithi with Ananke Plexus](https://neo-pragnya.github.io/Ananke-Plexus/docs/guides/samya-dhrithi/).
- Why authority, feasibility and outcome stay separate:
  [Three verdicts for a release](https://neo-pragnya.github.io/Ananke-Plexus/docs/concepts/tensegrity-verdicts/).
- Every option and exit status:
  [the `ananke tensegrity` reference](https://neo-pragnya.github.io/Ananke-Plexus/docs/reference/tensegrity/).
