"""Shared check that a shipped JSON Schema and the Rust core agree.

For a *request* record (something Dhrithi reads), ``core_accepts`` calls the public API and returns
False when it raises :class:`dhrithi.ValidationError` (or another :class:`dhrithi.DhrithiError` for the
record's shape). For a *result* record (something Dhrithi writes), the accepted examples are real
outputs of the public API and ``core_accepts`` is None: the negative controls are then mutated
outputs, which the schema alone must reject.

Negative controls must be shape errors a schema can express (an unknown field, a missing required
field, a wrong type, a wrong ``schema`` constant, a value outside an enum or pattern). Rules only the
core can check (calendar-valid times, digest joins, cross-field arithmetic) are not schema
negatives.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from typing import Any

from jsonschema import Draft202012Validator

import dhrithi


def validator(name: str) -> Draft202012Validator:
    """A Draft 2020-12 validator for the shipped schema of record ``name``."""
    s = dhrithi.schema(name)
    Draft202012Validator.check_schema(s)
    return Draft202012Validator(s)


def check_agreement(
    name: str,
    accepted: Iterable[Any],
    rejected: Iterable[Any],
    core_accepts: Callable[[Any], bool] | None,
) -> None:
    """Every accepted example passes the schema (and the core); every negative control fails the
    schema (and the core, when there is a core validator for the record)."""
    v = validator(name)
    accepted, rejected = list(accepted), list(rejected)
    assert accepted, f"{name}: no accepted examples"
    assert rejected, f"{name}: no negative controls"
    for doc in accepted:
        errors = sorted(v.iter_errors(doc), key=str)
        assert not errors, f"{name}: schema rejects an accepted example: {errors[0].message}"
        if core_accepts is not None:
            assert core_accepts(doc), f"{name}: the core rejects an accepted example"
    for doc in rejected:
        assert not v.is_valid(doc), f"{name}: schema accepts a negative control: {doc!r}"[:400]
        if core_accepts is not None:
            assert not core_accepts(doc), f"{name}: the core accepts a negative control"[:400]


def raises_validation(fn: Callable[[Any], Any]) -> Callable[[Any], bool]:
    """``core_accepts`` built from a public function that raises on an invalid record."""

    def accepts(doc: Any) -> bool:
        try:
            fn(doc)
        except dhrithi.DhrithiError:
            return False
        return True

    return accepts


def mutate(doc: Any, path: str, value: Any = ..., *, delete: bool = False) -> Any:
    """A deep copy of ``doc`` with the dotted ``path`` replaced (or deleted). List items use digits."""
    out = copy.deepcopy(doc)
    parts = path.split(".")
    cur = out
    for p in parts[:-1]:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    last = parts[-1]
    key: Any = int(last) if isinstance(cur, list) else last
    if delete:
        del cur[key]
    else:
        cur[key] = value
    return out


def shape_negatives(doc: dict[str, Any], *, required: str, typed: str) -> list[dict[str, Any]]:
    """The four standard negatives for a top-level record: an unknown field, a missing ``required``
    field, a wrong type for ``typed`` and a wrong ``schema`` constant."""
    return [
        dict(doc, unexpected_field=1),
        mutate(doc, required, delete=True),
        mutate(doc, typed, ["not", "the", "right", "type"]),
        dict(doc, schema=str(doc.get("schema", "dhrithi.x/1")).replace("/1", "/2")),
    ]
