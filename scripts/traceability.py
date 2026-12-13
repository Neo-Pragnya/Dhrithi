"""Generate docs/traceability.md from the acceptance IDs found in the test suites.

    python scripts/traceability.py          # rewrite docs/traceability.md
    python scripts/traceability.py --check  # exit 1 if an owned ID has no test or the file is stale

A test proves an ID when the ID appears in its name (``test_dhr_wire_ac02_...``, Rust
``fn dhr_wire_ac02_...``) or its docstring (``DHR-WIRE-AC02``), or in an acceptance scenario.
The table below is the only hand-kept part: status and what each test does *not* prove.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs" / "traceability.md"

# (packet, ID, owned in Stage A, status, what the tests do not prove)
ROWS: list[tuple[str, str, bool, str, str]] = [
    (
        "DHR-COMPILE",
        "DHR-COMPILE-AC01",
        True,
        "pass",
        "That a real runtime hook is verified as root-run and pre-dispatch; the test uses the compiled rule's declared scope and point.",
    ),
    (
        "DHR-COMPILE",
        "DHR-COMPILE-AC02",
        True,
        "pass",
        "That a target's capability declaration is truthful; the matrix compares declarations only.",
    ),
    (
        "DHR-COMPILE",
        "DHR-COMPILE-AC03",
        True,
        "pass",
        "Duplicate detection across separately compiled bundles (only within one requirement set or bundle).",
    ),
    (
        "DHR-COMPILE",
        "DHR-COMPILE-AC04",
        True,
        "pass",
        "Which bundle the runtime actually loaded; the receipt's digest is the runtime's claim.",
    ),
    (
        "DHR-WIRE",
        "DHR-WIRE-AC01",
        True,
        "pass",
        "Interception: a matching receipt is a capability claim, not proof that every dispatch was intercepted (completeness is never assessed).",
    ),
    (
        "DHR-WIRE",
        "DHR-WIRE-AC02",
        True,
        "pass",
        "Hook timing in a live runtime; the mode and enforcement point are as declared in the receipt.",
    ),
    (
        "DHR-WIRE",
        "DHR-WIRE-AC03",
        True,
        "pass",
        "Durability against power loss or disk failure beyond SQLite's WAL + synchronous=FULL guarantees; behaviour on network file systems.",
    ),
    (
        "DHR-WIRE",
        "DHR-WIRE-AC04",
        True,
        "pass",
        "Which of two conflicting payloads is true; the store keeps the first and records the second for investigation.",
    ),
    (
        "DHR-WIRE",
        "DHR-WIRE-AC05",
        True,
        "pass",
        "Migration of a major-2 record; it is refused, not translated.",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC01",
        True,
        "partial",
        "The race: two workers competing for the last slot needs the atomic budget ledger (Stage B). Stage A proves the inclusive boundary only.",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC02",
        False,
        "open",
        "Stage B (retry key idempotence after a lost acknowledgement).",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC03",
        False,
        "open",
        "Stage B (identity conflict on a reused key).",
    ),
    ("DHR-BUDGET", "DHR-BUDGET-AC04", False, "open", "Stage B (timeout after confirmed dispatch)."),
    (
        "INT-QUALITY",
        "INT-QUALITY-AC01",
        True,
        "pass",
        "The release decision itself, which belongs to the consumer; Dhrithi supplies the aggregation semantics.",
    ),
    (
        "INT-QUALITY",
        "INT-QUALITY-AC02",
        True,
        "pass",
        "Why evidence is missing; the caller marks a check unknown.",
    ),
    (
        "INT-QUALITY",
        "INT-QUALITY-AC03",
        True,
        "pass",
        "Other mutants of the comparator (only the strict-for-inclusive substitution is exercised).",
    ),
    (
        "INT-QUALITY",
        "INT-QUALITY-AC04",
        False,
        "open",
        "Not a Dhrithi deliverable: the causal-recovery domain check belongs to the consumer's evaluator.",
    ),
    (
        "INT-RELEASE",
        "INT-RELEASE-AC02",
        True,
        "pass",
        "Platforms other than the one the wheel gate runs on (CI runs it on Linux; locally on macOS arm64).",
    ),
]

# --- ledger (Stage B) ---
# Rows owned by the ledger work package. A row here replaces the Stage A row with the same ID in
# place; IDs new in Stage B are appended after the Stage A rows.
_LEDGER_ROWS: list[tuple[str, str, bool, str, str]] = [
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC01",
        True,
        "pass",
        "That a runtime calls the ledger before every dispatch (the ledger proves atomicity inside the store only); "
        "races on network file systems or across machines sharing one SQLite file; more than two contenders per round.",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC02",
        True,
        "pass",
        "That the runtime reuses the same action key on its retry; a retransmission with a new key is a new attempt.",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC03",
        True,
        "pass",
        "Which of the two requests the caller meant; only trace, time, lease, epoch and worker may differ on a replay.",
    ),
    (
        "DHR-BUDGET",
        "DHR-BUDGET-AC04",
        True,
        "pass",
        "That the runtime reports dispatch and timeout truthfully; only the reserved-attempt unit is settled "
        "(deadline, token and destination-slot units are refused as unsupported).",
    ),
    (
        "DHR-PROVENANCE",
        "DHR-PROVENANCE-AC01",
        True,
        "pass",
        "That the receipt is authentic or that the instance really loaded that bundle (no signatures); "
        "joins by deployment_id and bundle digest only, not by request time.",
    ),
    (
        "DHR-PROVENANCE",
        "DHR-PROVENANCE-AC02",
        True,
        "pass",
        "Which side is right: the verifier reports the contradiction, not whether the bundle or the receipt was altered.",
    ),
    (
        "DHR-PROVENANCE",
        "DHR-PROVENANCE-AC03",
        True,
        "pass",
        "Why the file is missing, or a redacted artifact's disposition (the manifest has no redaction field yet).",
    ),
    (
        "DHR-PROVENANCE",
        "DHR-PROVENANCE-AC04",
        True,
        "pass",
        "Duplicate keys in a `file` artifact, which is digested as raw bytes and never parsed.",
    ),
    (
        "INT-RELEASE",
        "INT-RELEASE-AC03",
        True,
        "pass",
        "That a migration record is correct or approved; it only proves the change was declared for exactly these two bundle digests. "
        "Only the five semantic rule fields (and removed rules) are classed as needing a migration.",
    ),
    (
        "INT-RELEASE",
        "INT-RELEASE-AC04",
        True,
        "pass",
        "Compatibility beyond digest equality (a dependency is compatible only when its digest is the declared one); "
        "the reference demo's own artifacts are not part of this repository.",
    ),
]
_LEDGER_BY_ID = {row[1]: row for row in _LEDGER_ROWS}
_STAGE_A_IDS = {row[1] for row in ROWS}
ROWS = [_LEDGER_BY_ID.get(row[1], row) for row in ROWS] + [
    row for row in _LEDGER_ROWS if row[1] not in _STAGE_A_IDS
]
# --- signals (Stage B) ---
SYNTH = "Synthetic fixtures only; nothing here observes a real runtime."
SIGNALS_ROWS: list[tuple[str, str, bool, str, str]] = [
    (
        "DHR-OBS",
        "DHR-OBS-AC01",
        True,
        "pass",
        f"{SYNTH} That the two counters cover the same population; the projection assumes it and flags errors > requests.",
    ),
    (
        "DHR-OBS",
        "DHR-OBS-AC02",
        True,
        "pass",
        f"{SYNTH} Clock agreement between producer and consumer; ages use the caller's as_of.",
    ),
    (
        "DHR-OBS",
        "DHR-OBS-AC03",
        True,
        "pass",
        f"{SYNTH} Detection of a reset that lands above the start value (a counter that resets and grows past its old value looks monotonic).",
    ),
    (
        "DHR-OBS",
        "DHR-OBS-AC04",
        True,
        "pass",
        f"{SYNTH} That a valid capture time is truthful; only its presence, format and order against receive time are checked.",
    ),
    (
        "DHR-SLO",
        "DHR-SLO-AC01",
        True,
        "pass",
        f"{SYNTH} That the eligibility and good-event counts were collected correctly; Dhrithi evaluates the counts it is given.",
    ),
    (
        "DHR-SLO",
        "DHR-SLO-AC02",
        True,
        "pass",
        f"{SYNTH} The low-volume handling policy that follows insufficient traffic (left to the consumer).",
    ),
    (
        "DHR-SLO",
        "DHR-SLO-AC03",
        True,
        "pass",
        f"{SYNTH} Threshold selection; the policy thresholds are inputs. Alert delivery is out of scope.",
    ),
    (
        "DHR-SLO",
        "DHR-SLO-AC04",
        True,
        "pass",
        f"{SYNTH} That a live canary stops; only an offline fixture record is evaluated (environment offline_fixture).",
    ),
    (
        "DHR-BIND",
        "DHR-BIND-AC01",
        True,
        "pass",
        f"{SYNTH} That the grant reflects what the runtime enforces; grants and runtime capabilities are declarations.",
    ),
    (
        "DHR-BIND",
        "DHR-BIND-AC02",
        True,
        "pass",
        f"{SYNTH} Plugin discovery or loading; the advertised major is an input.",
    ),
    (
        "DHR-BIND",
        "DHR-BIND-AC03",
        True,
        "pass",
        f"{SYNTH} Retention of stored run results (never pruned); the SQLite proof is one machine and a local file system.",
    ),
    (
        "DHR-REGRESS",
        "DHR-REGRESS-AC01",
        True,
        "pass",
        f"{SYNTH} That the reviewed expectation is right; the oracle grades the fixture against it.",
    ),
    (
        "DHR-REGRESS",
        "DHR-REGRESS-AC02",
        True,
        "pass",
        f"{SYNTH} That a real product behaves like the candidate trace; the candidate events are supplied.",
    ),
    (
        "DHR-REGRESS",
        "DHR-REGRESS-AC03",
        True,
        "pass",
        f"{SYNTH} Textual quality of the answer; only outcome kind, revision, section and timing are graded.",
    ),
    (
        "DHR-REGRESS",
        "DHR-REGRESS-AC04",
        True,
        "pass",
        f"{SYNTH} Reviewer authority or approval workflow; the book records who and why, it does not authenticate.",
    ),
    (
        "INT-QUALITY",
        "INT-QUALITY-AC04",
        True,
        "pass",
        f"{SYNTH} Branch identity in a real trace; the helper trusts the run, branch and parent IDs it is given.",
    ),
    (
        "INT-GUIDE",
        "INT-GUIDE-AC01",
        True,
        "pass",
        f"{SYNTH} The example uses Dhrithi's loose recovery-attempt check as a stand-in; the integrating product's own failure-recognition evaluator is not run.",
    ),
    (
        "INT-GUIDE",
        "INT-GUIDE-AC02",
        True,
        "pass",
        f"{SYNTH} As AC01: the loose check stands in for the native evaluator.",
    ),
    (
        "INT-GUIDE",
        "INT-GUIDE-AC03",
        True,
        "pass",
        f"{SYNTH} The projection numbers come from the optional numerical package and are checked only when it is installed; the mirror's real capacity is never observed.",
    ),
    (
        "INT-GUIDE",
        "INT-GUIDE-AC04",
        True,
        "pass",
        f"{SYNTH} How a real stream marks itself incomplete; the trace carries complete=false.",
    ),
    (
        "INT-PROMISE",
        "INT-PROMISE-AC01",
        True,
        "pass",
        f"{SYNTH} That adapter coverage is verified at a real interception point; the receipt is a capability claim.",
    ),
    (
        "INT-PROMISE",
        "INT-PROMISE-AC02",
        True,
        "pass",
        f"{SYNTH} The zero is checked from the numerical package only when it is installed; without it the route mask alone is shown.",
    ),
    (
        "INT-PROMISE",
        "INT-PROMISE-AC03",
        True,
        "pass",
        f"{SYNTH} That the prediction was right; it is preserved, not validated.",
    ),
]
_SIGNALS_IDS = {row[1] for row in SIGNALS_ROWS}
ROWS = [row for row in ROWS if row[1] not in _SIGNALS_IDS] + SIGNALS_ROWS


def _id_forms(ac: str) -> tuple[str, str]:
    return ac, ac.lower().replace("-", "_")


def find_tests() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {row[1]: [] for row in ROWS}
    # Python tests: function names and docstrings.
    for path in sorted((REPO / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                doc = ast.get_docstring(node) or ""
                for ac in found:
                    upper, lower = _id_forms(ac)
                    if lower in node.name or re.search(rf"\b{re.escape(upper)}\b", doc):
                        found[ac].append(f"`{path.relative_to(REPO).as_posix()}::{node.name}`")
    # Rust tests: function names.
    for path in sorted((REPO / "crates").rglob("*.rs")):
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r"fn (\w+)\s*\(", text):
            for ac in found:
                if _id_forms(ac)[1] in name:
                    found[ac].append(f"`{path.relative_to(REPO).as_posix()}::{name}`")
    # Acceptance scenarios: the ID in a scenario title.
    for path in sorted((REPO / "acceptance" / "features").glob("*.feature")):
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*Scenario:\s*(.+)", line)
            if m:
                for ac in found:
                    if ac in m.group(1):
                        found[ac].append(
                            f"`{path.relative_to(REPO).as_posix()}` — {m.group(1).strip()}"
                        )
    return found


def render(found: dict[str, list[str]]) -> str:
    lines = [
        "---",
        "title: Traceability",
        "description: Each acceptance ID owned by Dhrithi, its status, the tests that prove it and what they do not prove.",
        "---",
        "",
        "# Traceability",
        "",
        "Generated by `scripts/traceability.py` from the test suites; do not edit by hand.",
        "`tests/test_traceability.py` fails when an owned ID has no test or this file is stale.",
        "",
        "Status: **pass** (every part of the criterion has a passing named test), **partial** (some",
        "part does; the rest is named), **open** (not built in this stage). Golden vectors cover only",
        "part of each criterion; the named tests carry the rest.",
        "",
        "| Packet | Acceptance ID | Status | Tests | Not proven by these tests |",
        "|---|---|---|---|---|",
    ]
    for packet, ac, _owned, status, note in ROWS:
        tests = "<br>".join(found[ac]) if found[ac] else "—"
        lines.append(f"| {packet} | `{ac}` | {status} | {tests} | {note} |")
    lines.append("")
    return "\n".join(lines)


def problems(found: dict[str, list[str]]) -> list[str]:
    out = []
    for _packet, ac, owned, status, _note in ROWS:
        if owned and not found[ac]:
            out.append(f"{ac} is owned in this stage but no test names it")
        if status in ("pass", "partial") and not found[ac]:
            out.append(f"{ac} is marked {status} without a test")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Generate docs/traceability.md")
    p.add_argument("--check", action="store_true")
    opts = p.parse_args(argv)
    found = find_tests()
    text = render(found)
    errs = problems(found)
    if opts.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            errs.append("docs/traceability.md is stale: run python scripts/traceability.py")
        for e in errs:
            print(e, file=sys.stderr)
        return 1 if errs else 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    for e in errs:
        print(e, file=sys.stderr)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
