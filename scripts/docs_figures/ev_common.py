"""Shared helpers for the evidence-side generators (Area B): inputs from examples/evidence/, and small runners.

Registers nothing. The other ``ev_*.py`` modules import from here. Every helper calls dhrithi; none computes a
domain answer itself.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from realdata import DATA, REPO
from svgkit import expect

import dhrithi

EV = REPO / "examples" / "evidence"
EV_DATA = EV / "data"
AUDIT = EV / "audit"
VERSION = dhrithi.__version__
BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"


def ev_text(name: str) -> str:
    """Raw text of ``examples/evidence/data/<name>``."""
    return (EV_DATA / name).read_text(encoding="utf-8")


def ev_load(name: str) -> dict[str, Any]:
    """A fresh parsed copy of ``examples/evidence/data/<name>``."""
    value: dict[str, Any] = json.loads(ev_text(name))
    return value


def check_copies() -> None:
    """The evidence folder keeps byte copies of shared fixtures; a figure must not draw from a stale copy."""
    expect(
        (EV_DATA / "decision.json").read_bytes() == (DATA / "decision.json").read_bytes(),
        "examples/evidence/data/decision.json equals examples/data/decision.json",
    )
    for name in ("contract.json", "receipt.json", "decision.json"):
        expect(
            (AUDIT / "records" / name).read_bytes() == (DATA / name).read_bytes(),
            f"examples/evidence/audit/records/{name} equals examples/data/{name}",
        )


def source(module: str) -> str:
    return f"Recorded with dhrithi {VERSION} by scripts/docs_figures/{module}"


def cli_json(value: Any) -> str:
    """JSON the way the dhrithi CLI prints it (indent 2, sorted keys)."""
    return json.dumps(value, indent=2, sort_keys=True)


def plain(value: Any) -> Any:
    """A result dataclass as plain JSON values (the same conversion the CLI applies before printing)."""
    import dataclasses
    from enum import Enum

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return value


def request(n: int, worker: str, lease: str, epoch: int, *, second: int | None = None) -> Any:
    """The reservation request for attempt n of run guide-17, as in examples/evidence/two_workers_budget.py."""
    return dhrithi.ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id="trace-17",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id=lease,
        epoch=epoch,
        worker_id=worker,
        limit_inclusive=3,
        time=f"2026-01-01T00:00:{n if second is None else second:02d}Z",
    )


def settle(store: Any, n: int, what: str, lease: str = "lease-a", epoch: int = 1) -> Any:
    cmd = dhrithi.settlement(
        "guide-17",
        f"guide-17/retrieve/{n}",
        what,
        lease_id=lease,
        epoch=epoch,
        time="2026-01-01T00:00:30Z",
    )
    return dhrithi.observe(store, cmd)


@contextmanager
def audit_copy() -> Iterator[Path]:
    """A throwaway copy of examples/evidence/audit (the committed folder is never changed)."""
    with tempfile.TemporaryDirectory(prefix="dhrithi-ev-") as tmp:
        root = Path(tmp) / "audit"
        shutil.copytree(AUDIT, root)
        yield root


def tamper_cases() -> list[tuple[str, str, str, Callable[[Path], None]]]:
    """The changes provenance_verify.py makes to the audit folder: (id, label, what was done, change)."""

    def reindent(root: Path) -> None:
        p = root / "records" / "receipt.json"
        p.write_text(json.dumps(json.loads(p.read_text(encoding="utf-8"))), encoding="utf-8")

    def edit(root: Path) -> None:
        (root / "reports" / "gate.txt").write_text("guide-r7 gate: all good\n", encoding="utf-8")

    def delete(root: Path) -> None:
        (root / "records" / "receipt.json").unlink()

    def link(root: Path) -> None:
        outside = root.parent / "outside.txt"
        outside.write_text("not part of the evidence\n", encoding="utf-8")
        gate = root / "reports" / "gate.txt"
        gate.unlink()
        os.symlink(outside, gate)

    return [
        ("reindent", "Receipt re-indented", "records/receipt.json rewritten on one line", reindent),
        ("edit", "Report edited", "reports/gate.txt now reads: guide-r7 gate: all good", edit),
        ("delete", "Receipt deleted", "records/receipt.json removed", delete),
        (
            "link",
            "Link out of the folder",
            "reports/gate.txt replaced by a link to ../outside.txt",
            link,
        ),
    ]


def verify_after(change: Callable[[Path], None] | None) -> Any:
    with audit_copy() as root:
        if change is not None:
            change(root)
        return dhrithi.verify(root)


def deep(value: Any) -> Any:
    return copy.deepcopy(value)
