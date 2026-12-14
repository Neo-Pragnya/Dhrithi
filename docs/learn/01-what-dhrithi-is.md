---
title: "1. What Dhrithi is"
description: "The problem Dhrithi solves, the three records it works with, and when to use it."
---

# 1. What Dhrithi is, and when to use it

Dhrithi is a Python package that lets two programs agree, in records anyone can check later, on **what was
promised, what a runtime claims it does, and what it decided**. This page explains the problem with one small
example, introduces the three records, and helps you decide whether Dhrithi fits your problem. Reading time:
about 10 minutes. No code yet.

## The problem in one example

A team runs an AI agent that answers questions from a guide. It may call a retrieval service, and someone wrote
down a rule for that:

> *GUIDE-17, revision r7:* the agent may make **at most 3 retrieval attempts per run**.

Somewhere else, a **runtime** (the program that actually runs the agent and dispatches its calls) enforces
*some* limit. Three questions follow, and they are harder than they look:

1. **What was promised?** Is the limit 3, or "fewer than 3" (which is 2)? Which revision of the rule?
2. **What does the runtime claim?** Does it *stop* a fourth attempt before it is sent, or does it only *watch*
   and report it afterwards? For which version of the rules?
3. **What did it decide?** When the agent asked for a fourth attempt, was it refused, and does that refusal
   agree with the limit?

Months later an auditor asks: *was the limit that ran the limit that was written?* If the answers live in log
lines, config files and people's memory, nobody can show it. Dhrithi turns each answer into a strict JSON
record, ties the records together, and checks them.

## The three records

![Three records tied together by one digest: a requirement is compiled into a contract bundle with a SHA-256 digest, a runtime's receipt and its decision event both name that digest, and Dhrithi reports coverage supported, the decision valid, and the rule exercised once](../assets/figures/three-records.svg)

The figure is drawn from a real run on the synthetic fixture files in
[`examples/data/`](../../examples/data/requirements.json). Each box is one record:

| Record | Who writes it | What it says |
| --- | --- | --- |
| **Contract bundle** (`dhrithi.contract/1`) | Dhrithi, by compiling your requirements | "These rules, from these sources, for this subject and release." |
| **Receipt** (`dhrithi.receipt/1`) | the runtime | "For the bundle with this digest, in this deployment, I claim each rule in this way." |
| **Decision** (`dhrithi.decision/1`) | the runtime, once per decision | "For this action, with this much already used, I admitted it or refused it before sending it." |

The words in that table, defined once:

- A **requirement set** is the rule as people wrote it: a subject (here `guide-agent`), the sources it comes
  from (`GUIDE-17` revision `r7`) and one **obligation** per rule (retrieve, at most 3, per run).
- **Compiling** turns the requirement set into a **contract bundle**: the same rules in one exact, closed form.
  "At most 3" becomes `limit_inclusive: 3`. "Fewer than 3" would become `limit_inclusive: 2`. A rule that does not
  say which it means is refused, never guessed.
- The bundle's **digest** is the SHA-256 of its **canonical bytes** (one fixed way of writing the JSON). For the
  example bundle it is `259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7`. Change one character
  of a rule and the digest changes. That is what makes the digest a name you can trust.
- A **receipt** is the runtime's claim about the bundle. It names the bundle by its digest, so a receipt written
  for a different bundle cannot be mistaken for this one.
- A **decision event** is one decision the runtime took. It also names the digest, the rule, how much was
  already used (`current`), how much more was asked for (`requested_increment`) and the limit. In the example the
  agent had used 3 attempts and asked for 1 more; 3 + 1 is more than 3, so the decision is
  `reject_before_dispatch`.

All three are defined in the [glossary](glossary.md), which lists every term these pages use.

## What Dhrithi checks

With those three records, Dhrithi answers the auditor's question in parts:

- **Coverage**: does the receipt claim every rule of *exactly this* bundle, release and deployment, in the way the
  rule requires? In the example the answer is `supported`, with 1 of 1 rules covered *preventively* (stopped before
  dispatch). [Lesson 6](06-obligations-and-coverage.md) covers this.
- **Validity of each decision**: a decision whose action disagrees with its own numbers is refused. A decision
  that says "admitted" with 3 + 1 against a limit of 3 never passes validation.
- **Exercised**: given decision events, Dhrithi counts how often each rule was actually applied. In the example,
  once.

It also keeps the evidence: a delivery of the same decision event twice is recorded once
([lesson 8](08-keeping-evidence.md)), and a folder of records can be verified later by someone who has only the
files ([lesson 10](10-proving-it-later.md)).

## What Dhrithi does not do

Knowing the limits saves time:

- **It does not run or stop anything.** It has no hook inside any agent runtime and sends nothing over a network.
  The runtime enforces; Dhrithi defines what it must honour and checks the records it produces.
- **A receipt is a claim, not proof.** A matching receipt means the runtime *says* it enforces each rule. That
  every call really went through the check (`complete`) is never assessed. Decision events show that a rule was
  *exercised*, not that every call was seen.
- **It does not make the release decision.** It aggregates checks into `pass`, `fail` or `inconclusive`. Whether
  to ship is your call.
- **It does not forecast capacity** or measure production systems. Every example in this repository is a
  **synthetic executed fixture**: real code run on made-up inputs.

## When to use it

Dhrithi fits when **two parties must agree on a limit and show it later**:

- an agent platform must show, before a release, that its runtime enforces every limit the product team wrote,
  for this exact release;
- two services exchange decisions, and an auditor must be able to recompute each one from the record alone;
- a pipeline receives the same event more than once and must store it exactly once, and keep a changed copy
  apart as a conflict instead of overwriting the first.

It is the wrong tool when you need a rate limiter inside your program (use one; Dhrithi can then check the
records it writes), a general JSON Schema validator for arbitrary documents, or a metrics system.

## What you learned

- The problem: a written limit, a runtime's claim about it and the runtime's decisions must agree, and that
  must be provable later.
- The three records: **contract bundle** (what was promised), **receipt** (what the runtime claims) and
  **decision** (what it decided), tied together by the bundle's **digest**.
- Dhrithi checks and keeps records. It does not enforce, and it does not decide releases.

**Next:** [2. Install and first run](02-first-run.md): install the package and reproduce the figure above
with five commands and one short script.
