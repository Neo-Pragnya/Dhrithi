"""Bytes-in and batch entry points.

The realistic input is the raw JSON bytes of a record as received. These functions hand those
bytes to the Rust core unchanged (no ``json.loads`` / ``json.dumps`` in Python), cross the
boundary once per batch, and return small results: a digest string, a validity flag, a status.
The full report (issues, an import outcome, a coverage report) is built only when you ask for it.

Every answer equals the one the single-record functions give for the same input
(:func:`dhrithi.content_digest`, :func:`dhrithi.validate`, :func:`dhrithi.record_event`,
:func:`dhrithi.assess_coverage`); the test suite checks this.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any, TypeVar, overload

from dhrithi import _native
from dhrithi._bridge import check_encodable, error_from, result, text_arg, to_text
from dhrithi.errors import DhrithiError, Issue, ValidationError
from dhrithi.types import CoverageReport, CoverageStatus, ImportOutcome, ValidationReport

Record = bytes | bytearray | memoryview | str | Mapping[str, Any]

_SCHEMAS = {
    "contract": "dhrithi.contract/1",
    "receipt": "dhrithi.receipt/1",
    "decision": "dhrithi.decision/1",
}


def as_bytes(record: Any) -> bytes:
    """The JSON bytes of a record argument: ``bytes`` as given, ``str`` as JSON text (UTF-8), and
    a mapping (or an object with ``to_json()``) serialized the way the single-record functions do."""
    if isinstance(record, bytes):
        return record
    if isinstance(record, bytearray | memoryview):
        return bytes(record)
    if isinstance(record, str):
        if not record.isascii():
            check_encodable(record)
        return record.encode("utf-8")
    return to_text(record).encode("ascii")


T = TypeVar("T")


def _take(value: T | None, envelope: str | None) -> T:
    """The value of a lean native return, or the typed exception its error envelope names."""
    if envelope is not None or value is None:
        raise error_from(
            json.loads(envelope or '{"error":{"code":"store_failure","message":"no result"}}')
        )
    return value


def digest_bytes(data: bytes) -> str:
    """SHA-256 of the canonical form of JSON text given as bytes.

    Strict read, profile checks, canonical bytes and SHA-256 happen in one pass in Rust, without
    building a value tree. Raises :class:`~dhrithi.ValidationError` for out-of-profile input
    (``duplicate_key``, ``float_not_allowed``, ``non_ascii_string``, ``unsafe_integer``,
    ``invalid_json``, ...), exactly as :func:`dhrithi.content_digest` does for the same bytes.
    """
    return _take(*_native.digest_bytes(data))


def canonicalize_bytes(data: bytes) -> tuple[bytes, str]:
    """Canonical bytes and their SHA-256 for JSON text given as bytes (one pass, see
    :func:`digest_bytes`)."""
    canonical, digest, err = _native.canonical_bytes(data)
    return _take(canonical, err), _take(digest, err)


class RecordCheck:
    """The lean result of validating one record.

    ``valid``, ``kind`` and ``sha256`` (the canonical digest, ``None`` when the bytes did not pass
    the strict reader) are plain attributes; ``issues`` and :meth:`report` are built on first use.
    """

    __slots__ = ("_issues", "_issues_json", "kind", "sha256", "valid")

    def __init__(
        self, valid: bool, kind: str | None, sha256: str | None, issues_json: str | None
    ) -> None:
        self.valid = valid
        self.kind = kind
        self.sha256 = sha256
        self._issues_json = issues_json
        self._issues: tuple[Issue, ...] | None = None

    @property
    def schema(self) -> str | None:
        """The schema the record was validated against."""
        return None if self.kind is None else _SCHEMAS[self.kind]

    @property
    def issues(self) -> tuple[Issue, ...]:
        """Every issue found (empty when valid)."""
        if self._issues is None:
            raw = [] if self._issues_json is None else json.loads(self._issues_json)
            self._issues = tuple(Issue(i["code"], i["path"], i["message"]) for i in raw)
        return self._issues

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(i.code for i in self.issues)

    def report(self) -> ValidationReport:
        """The same :class:`~dhrithi.ValidationReport` :func:`dhrithi.validate` returns."""
        return ValidationReport(
            valid=self.valid, kind=self.kind, schema=self.schema, issues=self.issues
        )

    def __repr__(self) -> str:
        return f"RecordCheck(valid={self.valid}, kind={self.kind!r}, sha256={self.sha256!r})"


def validate_bytes(data: bytes, kind: str | None = None) -> RecordCheck:
    """Validate one v1 record given as bytes and compute its canonical digest, from one parse.

    An invalid record is a result (``valid`` false), not an exception; a bad ``kind`` raises.
    """
    return RecordCheck(
        *_take(*_native.check_bytes(data, text_arg(kind or "", "kind", "invalid_value")))
    )


def validate_many(records: Iterable[Record], kind: str | None = None) -> list[RecordCheck]:
    """:func:`validate_bytes` for many records in one call (records in parallel), in order."""
    k = text_arg(kind or "", "kind", "invalid_value")
    checked = _take(*_native.check_many([as_bytes(r) for r in records], k))
    return [RecordCheck(*c) for c in checked]


def digest_many(records: Iterable[Record]) -> list[str | ValidationError]:
    """Canonical digests of many documents in one call (in parallel), in order.

    An item that fails the strict reader is returned as its :class:`~dhrithi.ValidationError`
    (not raised), so one bad record does not hide the others' digests.
    """
    digests, errors = _native.digest_many([as_bytes(r) for r in records])
    out: list[str | ValidationError] = list(digests)  # type: ignore[arg-type]
    for i, env in errors:
        exc = error_from(json.loads(env))
        out[i] = exc if isinstance(exc, ValidationError) else ValidationError(exc.code, exc.message)
    return out


class ImportBatch(Sequence[ImportOutcome | DhrithiError]):
    """The outcomes of :func:`record_events`, in input order.

    ``statuses`` gives every status at once (``accepted``, ``duplicate``, ``conflict`` or
    ``rejected``). Indexing returns the full :class:`~dhrithi.ImportOutcome` for an imported event,
    or the :class:`~dhrithi.DhrithiError` a rejected event raised in :func:`dhrithi.record_event`;
    each is built on first access.
    """

    def __init__(self, native: _native.ImportBatch) -> None:
        self._native = native
        self.statuses: tuple[str, ...] = tuple(native.statuses())
        self._cache: dict[int, ImportOutcome | DhrithiError] = {}

    def __len__(self) -> int:
        return len(self.statuses)

    @overload
    def __getitem__(self, i: int) -> ImportOutcome | DhrithiError: ...
    @overload
    def __getitem__(self, i: slice) -> list[ImportOutcome | DhrithiError]: ...
    def __getitem__(
        self, i: int | slice
    ) -> ImportOutcome | DhrithiError | list[ImportOutcome | DhrithiError]:
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        n = len(self)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError(i)
        if i not in self._cache:
            env = json.loads(self._native.item(i))
            self._cache[i] = (
                ImportOutcome.from_json(env["result"]) if env["ok"] else error_from(env)
            )
        return self._cache[i]

    def __iter__(self) -> Iterator[ImportOutcome | DhrithiError]:
        return (self[i] for i in range(len(self)))

    def counts(self) -> dict[str, int]:
        """How many events got each status."""
        out: dict[str, int] = {}
        for s in self.statuses:
            out[s] = out.get(s, 0) + 1
        return out


def record_events(
    store: Any, events: Iterable[Record], *, bundle: Any | None = None
) -> ImportBatch:
    """Import many decision events into ``store`` in one atomic step.

    Each event is validated, scope-checked, joined (with ``bundle``) and canonicalized exactly as
    :func:`dhrithi.record_event` does (independent events in parallel); then the store applies
    every import and rejection in input order under one lock (memory) or one SQLite transaction.
    A later copy of a key in the same batch is a ``duplicate`` or ``conflict`` of the earlier one.
    With the default durability, every ``accepted`` outcome is on disk when this returns; a store
    failure raises :class:`~dhrithi.StoreError` and keeps nothing of the batch.
    """
    b = "" if bundle is None else to_text(bundle)
    native = _take(*_native.record_many(store.native, [as_bytes(e) for e in events], b))
    return ImportBatch(native)


class CoverageSummary:
    """The lean result of one assessment in :func:`assess_coverage_many`: the status, with the
    full :class:`~dhrithi.CoverageReport` built on first access of :attr:`report`."""

    __slots__ = ("_json", "_report", "status")

    def __init__(self, status: str, report_json: str) -> None:
        self.status = CoverageStatus(status)
        self._json = report_json
        self._report: CoverageReport | None = None

    @property
    def report(self) -> CoverageReport:
        if self._report is None:
            self._report = CoverageReport.from_json(json.loads(self._json))
        return self._report

    def __repr__(self) -> str:
        return f"CoverageSummary(status={self.status.value!r})"


def assess_coverage_many(
    bundle: Record,
    receipts: Sequence[Record],
    deployments: str | Sequence[str],
) -> list[CoverageSummary | DhrithiError]:
    """Assess many receipts against one bundle, which is read, validated and digested once.

    ``deployments`` is one expected deployment for every receipt, or one per receipt. Each item is
    a :class:`CoverageSummary`, or the :class:`~dhrithi.DhrithiError` that
    :func:`dhrithi.assess_coverage` would raise for that receipt. A bundle that is not even
    readable JSON raises.
    """
    deps = [deployments] * len(receipts) if isinstance(deployments, str) else list(deployments)
    deps = [text_arg(d, "deployment_id") for d in deps]
    if len(deps) != len(receipts):
        raise ValidationError(
            "invalid_request",
            f"{len(receipts)} receipts but {len(deps)} deployments",
            (Issue("invalid_request", "$.deployments", "one deployment per receipt"),),
        )
    items = _take(*_native.coverage_many(as_bytes(bundle), [as_bytes(r) for r in receipts], deps))
    out: list[CoverageSummary | DhrithiError] = []
    for status, payload in items:
        if status is None:
            try:
                result(payload)
            except DhrithiError as exc:
                out.append(exc)
        else:
            out.append(CoverageSummary(status, payload))
    return out
