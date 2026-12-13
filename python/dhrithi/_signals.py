"""Shared plumbing for the Stage B signal modules: calling the native operations and the exact
ratio type their results carry. No rule is evaluated here."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result, to_text

#: A request document: a mapping, JSON text (``str``) or UTF-8 JSON bytes as received.
Request = Mapping[str, Any] | str | bytes


def call(operation: str, request: Any) -> dict[str, Any]:
    """Run one native signals operation and unwrap its envelope."""
    out: dict[str, Any] = result(_native.signal(operation, to_text(request)))
    return out


def compose(schema: str, **parts: Any) -> str:
    """JSON text of a request assembled from documents, without re-parsing them in Python.

    Each part is converted with the same rules as any request argument; ``None`` parts are left
    out. The native reader checks the whole document strictly.
    """
    fields = [f'"schema":"{schema}"']
    for key, value in parts.items():
        if value is not None:
            fields.append(f'"{key}":{to_text(value)}')
    return "{" + ",".join(fields) + "}"


@dataclass(frozen=True)
class ExactRatio:
    """An exact non-negative ratio as the core computed it.

    ``numerator`` and ``denominator`` are kept as measured (2/100 stays 2/100, so the evidence
    behind a fraction is visible); ``reduced`` is the lowest-terms text (``"1/50"``, ``"6"``);
    ``decimal`` is the exact terminating decimal (``"0.02"``) or None when it does not terminate.
    An integer beyond the JSON safe range is None and ``reduced`` still carries the exact value.
    """

    numerator: int | None
    denominator: int | None
    reduced: str
    decimal: str | None

    def fraction(self) -> Fraction:
        """The value as a :class:`fractions.Fraction` (exact)."""
        return Fraction(self.reduced)

    @classmethod
    def from_json(cls, d: Mapping[str, Any] | None) -> ExactRatio | None:
        if d is None:
            return None
        return cls(d["numerator"], d["denominator"], d["reduced"], d["decimal"])
