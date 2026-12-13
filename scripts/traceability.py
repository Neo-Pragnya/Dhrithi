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
