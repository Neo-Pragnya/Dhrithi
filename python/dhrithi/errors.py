"""Exceptions raised by Dhrithi.

A malformed or out-of-profile input raises a :class:`DhrithiError` subclass carrying a stable
machine-readable ``code`` (see ``docs/reference/reason-codes.md``) and every issue found. A valid
input with a bad outcome (insufficient coverage, identity mismatch, a conflicting redelivery, a
failed verdict) is a result status, never an exception.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Issue:
    """One problem in an input, located by a JSON path such as ``$.rules[0].unit``."""

    code: str
    path: str
    message: str


class DhrithiError(Exception):
    """Base class. ``code`` is the leading reason code; ``issues`` lists every problem found."""

    def __init__(self, code: str, message: str, issues: tuple[Issue, ...] = ()) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.issues = issues


class ValidationError(DhrithiError):
    """The input is malformed, outside the wire profile, or not a valid v1 record."""


class UnsupportedVersionError(DhrithiError):
    """The input names a schema major (or a store format) this release does not support."""


class CompileError(ValidationError):
    """The requirement set is ambiguous or cannot be expressed in the v1 contract profile."""


class StoreError(DhrithiError):
    """The evidence store refused the operation (scope) or failed (I/O, locking)."""


FAMILIES: dict[str, type[DhrithiError]] = {
    "validation": ValidationError,
    "unsupported_version": UnsupportedVersionError,
    "compile": CompileError,
    "store": StoreError,
}
