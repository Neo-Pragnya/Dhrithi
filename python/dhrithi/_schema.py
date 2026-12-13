"""The JSON Schema files shipped with Dhrithi (Draft 2020-12, closed objects).

Every versioned record a third party produces or consumes has a schema file in the package's
``schemas/`` folder, named after the record: ``dhrithi.obs-window/1`` is
``dhrithi-obs-window-v1.schema.json``. The three v1 wire schemas (contract, receipt, decision) are the
specification's own files, byte for byte.

The Rust core stays the validator of record: it also checks what a schema cannot say (calendar-valid
times, digest joins, duplicate keys, cross-field rules). A schema accepts a superset of what the core
accepts, never a record the core would refuse for its shape.
"""

from __future__ import annotations

import json
import re
from importlib import resources
from typing import Any

_SUFFIX = ".schema.json"
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MAJOR = re.compile(r"[0-9]{1,4}")


def _folder() -> Any:
    return resources.files("dhrithi") / "schemas"


def _file_name(name: object) -> str | None:
    """``dhrithi.obs-window/1``, ``obs-window/1`` or ``obs-window`` → its file name; None for a
    name that cannot be a shipped record (so no other path is ever opened)."""
    if not isinstance(name, str):
        return None
    n = name.strip()
    if n.startswith("dhrithi."):
        n = n[len("dhrithi.") :]
    major = "1"
    if "/" in n:
        n, major = n.rsplit("/", 1)
    if len(n) > 64 or _NAME.fullmatch(n) is None or _MAJOR.fullmatch(major) is None:
        return None
    return f"dhrithi-{n}-v{major}{_SUFFIX}"


def schema_names() -> tuple[str, ...]:
    """The record names of every shipped schema (``dhrithi.contract/1``, ...), sorted."""
    out = []
    for entry in _folder().iterdir():
        fname = entry.name
        if fname.startswith("dhrithi-") and fname.endswith(_SUFFIX):
            stem = fname[len("dhrithi-") : -len(_SUFFIX)]
            base, _, major = stem.rpartition("-v")
            out.append(f"dhrithi.{base}/{major}")
    return tuple(sorted(out))


def schema_text(name: str) -> str:
    """The exact text of the shipped schema for record ``name``.

    Raises :class:`KeyError` naming the known records when there is no such schema.
    """
    fname = _file_name(name)
    entry = None if fname is None else _folder() / fname
    if entry is None or not entry.is_file():
        raise KeyError(f"no shipped schema for {name!r}; known: {', '.join(schema_names())}")
    text: str = entry.read_text(encoding="utf-8")
    return text


def schema(name: str) -> dict[str, Any]:
    """The shipped schema for record ``name``, parsed."""
    out: dict[str, Any] = json.loads(schema_text(name))
    return out
