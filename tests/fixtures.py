"""Fixture loading shared by the tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
CONFORMANCE = REPO / "conformance"
FIXTURE_DIGEST = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"


def wire_text(name: str) -> str:
    """Raw text of a vendored wire example."""
    return (CONFORMANCE / "wire" / f"{name}.json").read_text(encoding="utf-8")


def wire(name: str) -> dict[str, Any]:
    """A fresh parsed copy of a vendored wire example."""
    value: dict[str, Any] = json.loads(wire_text(name))
    return value


def vectors(operation: str | None = None) -> list[dict[str, Any]]:
    """The vendored Dhrithi golden vectors, optionally of one operation."""
    data: list[dict[str, Any]] = json.loads(
        (CONFORMANCE / "vectors" / "dhrithi-v1.json").read_text(encoding="utf-8")
    )
    return [v for v in data if operation in (None, v["operation"])]
