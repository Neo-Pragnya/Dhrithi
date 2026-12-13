"""The shipped schemas of the budget ledger (``dhrithi.reservation/1``, ``dhrithi.settlement/1``)
and of provenance (``dhrithi.manifest/1``, ``dhrithi.migration/1``) agree with the Rust core on
accepted examples and on shape negatives."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import dhrithi
from tests.fixtures import FIXTURE_DIGEST, wire
from tests.schema_agreement import check_agreement, mutate, raises_validation, shape_negatives

LEDGER = Path(__file__).resolve().parents[1] / "acceptance" / "fixtures" / "projects" / "ledger"
OTHER_DIGEST = "2e58c195c650cfc9a5ccbd4ff71c719608d716ad6b164f7a1f2d09de2fc23100"


def fixture(name: str) -> dict[str, Any]:
    value: dict[str, Any] = json.loads((LEDGER / name).read_text(encoding="utf-8"))
    return value


# ---------------------------------------------------------------------------------------------
# Budget ledger
# ---------------------------------------------------------------------------------------------


def reserve_on_a_fresh_store(doc: Any) -> None:
    dhrithi.reserve(dhrithi.EvidenceStore.memory("tenant-a"), doc)


def observe_on_a_fresh_store(doc: Any) -> None:
    dhrithi.observe(dhrithi.EvidenceStore.memory("tenant-a"), doc)


def test_reservation_schema_agrees_with_the_core() -> None:
    base = fixture("reserve-k1.json")
    accepted = [
        base,
        fixture("reserve-k5-stale.json"),
        dict(base, limit_inclusive=0, requested_increment=9007199254740991, epoch=7),
        dict(base, action_key="run/a@b.c_d-e", time="2028-02-29T23:59:59Z"),
    ]
    rejected = [
        *shape_negatives(base, required="action_key", typed="epoch"),
        dict(base, unit="billable_tokens"),
        dict(base, scope="worker"),
        dict(base, enforcement_point="after_dispatch"),
        dict(base, epoch=0),
        dict(base, requested_increment=0),
        dict(base, limit_inclusive=-1),
        dict(base, limit_inclusive=9007199254740992),
        dict(base, bundle_sha256=FIXTURE_DIGEST.upper()),
        dict(base, run_id="-starts-with-a-dash"),
        dict(base, time="2026-01-01 00:00:09Z"),
        dict(base, epoch="1"),
    ]
    check_agreement(
        "dhrithi.reservation/1", accepted, rejected, raises_validation(reserve_on_a_fresh_store)
    )


def test_settlement_schema_agrees_with_the_core() -> None:
    base = fixture("settle-k1-timeout.json")
    accepted = [
        base,
        fixture("settle-k1-dispatched.json"),
        fixture("settle-k1-succeeded.json"),
        dict(base, observation="released", epoch=9007199254740991),
        dict(base, observation="failed"),
    ]
    rejected = [
        *shape_negatives(base, required="observation", typed="run_id"),
        dict(base, observation="cancelled"),
        dict(base, epoch=0),
        dict(base, epoch=True),
        dict(base, lease_id=""),
        dict(base, time="2026-01-01T00:00:10+00:00"),
        mutate(base, "time", delete=True),
    ]
    check_agreement(
        "dhrithi.settlement/1", accepted, rejected, raises_validation(observe_on_a_fresh_store)
    )


# ---------------------------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------------------------


def verify_in(root: Path) -> Callable[[Any], None]:
    """Write the manifest into a fresh directory and verify it (absent artifacts are findings,
    not errors, so only a malformed manifest raises)."""
    counter = iter(range(1_000_000))

    def run(doc: Any) -> None:
        d = root / f"m{next(counter)}"
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps(doc), encoding="ascii")
        dhrithi.verify(d)

    return run


def test_manifest_schema_agrees_with_the_core(tmp_path: Path) -> None:
    base = fixture("evidence/manifest.json")
    minimal = {
        "schema": "dhrithi.manifest/1",
        "manifest_id": "m",
        "artifacts": [
            {
                "name": "a",
                "kind": "file",
                "path": "dir/.hidden/a...b c~",
                "sha256": "0" * 64,
                "required": False,
                "depends_on": [],
            }
        ],
    }
    accepted = [base, minimal, mutate(base, "artifacts.5.depends_on", [])]
    rejected = [
        *shape_negatives(base, required="artifacts", typed="manifest_id"),
        dict(base, artifacts=[]),
        mutate(base, "artifacts.0.extra", 1),
        mutate(base, "artifacts.5.depends_on.0.extra", 1),
        mutate(base, "artifacts.5.depends_on.0.sha256", delete=True),
        mutate(base, "artifacts.5.depends_on", {"name": "bundle-a"}),
        mutate(base, "artifacts.0.required", delete=True),
        mutate(base, "artifacts.0.required", "yes"),
        mutate(base, "artifacts.0.kind", "test_report"),
        mutate(base, "artifacts.0.sha256", "0" * 63),
        mutate(base, "artifacts.0.path", "../outside.json"),
        mutate(base, "artifacts.0.path", "/etc/passwd"),
        mutate(base, "artifacts.0.path", "bundles//a.json"),
        mutate(base, "artifacts.0.path", "bundles/./a.json"),
        mutate(base, "artifacts.0.path", "bundles\\a.json"),
        mutate(base, "artifacts.0.path", "c:/a.json"),
        mutate(base, "artifacts.0.path", "bundles/a\tb.json"),
        mutate(base, "artifacts.0.path", ""),
        mutate(base, "artifacts.0.path", "a" * 1025),
    ]
    check_agreement(
        "dhrithi.manifest/1", accepted, rejected, raises_validation(verify_in(tmp_path))
    )


def diff_against_the_scope_change(doc: Any) -> None:
    old = wire("contract")
    new = wire("contract")
    new["rules"][0]["scope"] = "worker"
    dhrithi.semantic_diff(old, new, doc)


def test_migration_schema_agrees_with_the_core() -> None:
    base = fixture("migration-scope.json")
    no_reason = {k: v for k, v in base.items() if k != "reason"}
    rich = dict(
        no_reason,
        from_bundle_sha256=OTHER_DIGEST,
        changes=[
            {"rule_id": "r1", "field": "rule", "from": "present", "to": None},
            {"rule_id": "r2", "field": "limit_inclusive", "from": 3, "to": -2},
            {"rule_id": "r3", "field": "x y", "from": [True, {"k": [1]}], "to": {}},
        ],
    )
    accepted = [base, no_reason, rich, dict(base, reason="")]
    rejected = [
        *shape_negatives(base, required="changes", typed="reason"),
        mutate(base, "changes.0.extra", 1),
        mutate(base, "changes.0.to", delete=True),
        mutate(base, "changes.0.field", 7),
        mutate(base, "changes.0.rule_id", "bad id"),
        dict(base, changes=[]),
        dict(base, changes="scope"),
        dict(base, from_bundle_sha256="not-a-digest"),
        mutate(base, "to_bundle_sha256", delete=True),
        mutate(base, "changes.0.to", 9007199254740992),
    ]
    check_agreement(
        "dhrithi.migration/1",
        accepted,
        rejected,
        raises_validation(diff_against_the_scope_change),
    )
