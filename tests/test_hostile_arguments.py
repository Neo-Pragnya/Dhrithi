"""Hostile arguments raise the documented typed exceptions, never a bare ``UnicodeEncodeError``
or ``OSError``.

A Python ``str`` can hold a lone surrogate, which has no UTF-8 form, so it cannot be handed to the
native module. Every public entry point that takes text (a document, an identifier, a kind, a
path) reports it as a :class:`dhrithi.ValidationError` with a stable code.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi import EvidenceStore
from tests.fixtures import wire

SUR = "\ud800"


def _calls(tmp_path: Path) -> list[tuple[str, Callable[[], Any]]]:
    mem = EvidenceStore.memory("acme")
    sql = EvidenceStore.open(tmp_path / "s.db", "acme")
    doc = '{"a":"' + SUR + '"}'
    return [
        ("loads_strict", lambda: dhrithi.loads_strict(doc)),
        ("validate", lambda: dhrithi.validate(doc)),
        ("validate kind", lambda: dhrithi.validate(wire("contract"), SUR)),
        ("validate_bytes kind", lambda: dhrithi.validate_bytes(b"{}", SUR)),
        ("validate_many", lambda: dhrithi.validate_many([doc])),
        ("validate_many kind", lambda: dhrithi.validate_many([b"{}"], SUR)),
        ("digest_many", lambda: dhrithi.digest_many([doc])),
        ("compile_contract", lambda: dhrithi.compile_contract(doc, "r1")),
        ("assess_coverage", lambda: dhrithi.assess_coverage(doc, doc, "dep")),
        (
            "assess_coverage deployment",
            lambda: dhrithi.assess_coverage(wire("contract"), wire("receipt"), SUR),
        ),
        ("assess_coverage_many", lambda: dhrithi.assess_coverage_many(doc, [doc], "dep")),
        (
            "assess_coverage_many deployment",
            lambda: dhrithi.assess_coverage_many(wire("contract"), [wire("receipt")], SUR),
        ),
        ("record_event", lambda: dhrithi.record_event(mem, doc)),
        ("record_events", lambda: dhrithi.record_events(sql, [doc])),
        ("reserve", lambda: dhrithi.reserve(sql, doc)),
        ("observe", lambda: dhrithi.observe(sql, doc)),
        ("budget_state", lambda: dhrithi.budget_state(sql, SUR)),
        ("grant_epoch", lambda: dhrithi.grant_epoch(sql, SUR, "lease")),
        ("memory tenant", lambda: EvidenceStore.memory(SUR)),
        ("memory deployment", lambda: EvidenceStore.memory("acme", SUR)),
        ("open tenant", lambda: EvidenceStore.open(tmp_path / "t.db", SUR)),
        ("open path", lambda: EvidenceStore.open(str(tmp_path / SUR), "acme")),
        ("get", lambda: sql.get(SUR, "e1")),
        ("semantic_diff", lambda: dhrithi.semantic_diff(doc, doc)),
        ("artifact_digest", lambda: dhrithi.artifact_digest("contract_bundle", doc)),
        ("artifact_digest kind", lambda: dhrithi.artifact_digest(SUR, b"{}")),
        ("verify", lambda: dhrithi.verify(SUR)),
        ("registry bind", lambda: dhrithi.BindingRegistry(sql).bind(SUR, {})),
        ("registry result", lambda: dhrithi.BindingRegistry(sql).result(SUR)),
    ]


def test_lone_surrogates_raise_typed_errors_everywhere(tmp_path: Path) -> None:
    untyped = []
    for name, call in _calls(tmp_path):
        try:
            call()
        except dhrithi.DhrithiError:
            continue
        except Exception as exc:  # the test reports what escaped
            untyped.append(f"{name}: {type(exc).__name__}: {exc}")
        else:
            untyped.append(f"{name}: no error")
    assert untyped == []


def test_a_lone_surrogate_in_json_text_is_invalid_json() -> None:
    with pytest.raises(dhrithi.ValidationError) as e:
        dhrithi.validate('{"schema":"' + SUR + '"}')
    assert e.value.code == "invalid_json"


@pytest.mark.parametrize("name", ["x" * 5000, "../../etc/passwd", "a/../../b/1", SUR, ""])
def test_schema_lookup_of_an_impossible_name_is_a_key_error(name: str) -> None:
    """``schema`` and ``schema_text`` raise the documented ``KeyError`` and never build a path
    from a name that cannot be a shipped record."""
    with pytest.raises(KeyError):
        dhrithi.schema(name)
    with pytest.raises(KeyError):
        dhrithi.schema_text(name)


def test_python_values_nested_beyond_the_interpreter_limit_are_nesting_too_deep() -> None:
    """A value nested far past the profile's depth bound raises ``nesting_too_deep``, not the
    interpreter's ``RecursionError``, on every path that serializes a Python value."""
    deep: Any = []
    for _ in range(100_000):
        deep = [deep]
    deep_map: Any = {}
    cur = deep_map
    for _ in range(100_000):
        cur["a"] = {}
        cur = cur["a"]
    for value in (deep, deep_map):
        for call in (
            dhrithi.content_digest,
            dhrithi.validate,
            lambda v: dhrithi.digest_many([v]),
            lambda v: dhrithi.record_event(EvidenceStore.memory("acme"), v),
            dhrithi.project_window,
        ):
            with pytest.raises(dhrithi.ValidationError) as e:
                call(value)
            assert e.value.code == "nesting_too_deep"
