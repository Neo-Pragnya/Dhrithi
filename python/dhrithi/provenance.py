"""Release evidence: the ``dhrithi.manifest/1`` manifest, the offline verifier and semantic diffs.

:func:`verify` reads one manifest and only the files it names, relative to the manifest's
directory, and reports each artifact and each join as ``verified``, ``missing_evidence``,
``invalid_evidence`` or ``integrity_conflict``. Missing evidence (repair the archive) and an
integrity conflict (investigate contradictory evidence) are never merged into one failure.

Joins checked:

- each receipt's ``bundle_sha256`` resolves to a bundle in the manifest by the digest of its bytes;
- each decision joins to the receipt of *its own deployment* naming the same bundle digest, then to
  that bundle, and must replay under that bundle's rule (an old deployment's trace is judged by
  the old rule, not the latest release);
- each ``depends_on`` digest equals the digest of the artifact found.

:func:`semantic_diff` compares two bundles rule by rule and requires an explicit
``dhrithi.migration/1`` record when a rule's meaning changes (operation, scope, unit, enforcement
point, mode) even though every JSON field name is unchanged.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result, text_arg
from dhrithi.batch import as_bytes
from dhrithi.errors import Issue, ValidationError

MANIFEST_SCHEMA = "dhrithi.manifest/1"
MIGRATION_SCHEMA = "dhrithi.migration/1"
ARTIFACT_KINDS = ("contract_bundle", "capability_receipt", "decision_event", "file")


class VerificationStatus(StrEnum):
    """Outcome of verification, from best to worst."""

    VERIFIED = "verified"
    MISSING_EVIDENCE = "missing_evidence"
    INVALID_EVIDENCE = "invalid_evidence"
    INTEGRITY_CONFLICT = "integrity_conflict"


class DiffStatus(StrEnum):
    """Outcome of :func:`semantic_diff`."""

    UNCHANGED = "unchanged"
    REVISED = "revised"
    MIGRATION_REQUIRED = "migration_required"
    MIGRATED = "migrated"


@dataclass(frozen=True)
class Finding:
    """One verifier finding. ``expected`` is the identity that was looked for; ``actual`` what was
    found instead (None when nothing was found)."""

    status: VerificationStatus
    code: str
    artifact: str
    message: str
    expected: Mapping[str, Any]
    actual: Mapping[str, Any] | None


@dataclass(frozen=True)
class VerificationReport:
    """Result of :func:`verify`."""

    status: VerificationStatus
    manifest_id: str
    artifacts: tuple[Mapping[str, Any], ...]
    joins: tuple[Mapping[str, Any], ...]
    findings: tuple[Finding, ...]

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> VerificationReport:
        return cls(
            status=VerificationStatus(d["status"]),
            manifest_id=d["manifest_id"],
            artifacts=tuple(d["artifacts"]),
            joins=tuple(d["joins"]),
            findings=tuple(
                Finding(**dict(f, status=VerificationStatus(f["status"]))) for f in d["findings"]
            ),
        )

    def codes(self) -> list[str]:
        """Finding codes in discovery order."""
        return [f.code for f in self.findings]


@dataclass(frozen=True)
class SemanticDiff:
    """Result of :func:`semantic_diff`. ``uncovered`` lists the semantic changes no migration
    covers; ``new_v1_issues`` lists what v1 cannot express in the new bundle."""

    status: DiffStatus
    old_sha256: str
    new_sha256: str
    changes: tuple[Mapping[str, Any], ...]
    uncovered: tuple[Mapping[str, Any], ...]
    migration_issues: tuple[Mapping[str, Any], ...]
    old_v1_issues: tuple[Mapping[str, Any], ...]
    new_v1_issues: tuple[Mapping[str, Any], ...]

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> SemanticDiff:
        return cls(
            status=DiffStatus(d["status"]),
            old_sha256=d["old_sha256"],
            new_sha256=d["new_sha256"],
            **{
                k: tuple(d[k])
                for k in (
                    "changes",
                    "uncovered",
                    "migration_issues",
                    "old_v1_issues",
                    "new_v1_issues",
                )
            },
        )


def verify(path: str | os.PathLike[str]) -> VerificationReport:
    """Verify a manifest file, or the ``manifest.json`` of a directory, offline. An unreadable or
    invalid manifest raises; every artifact or join problem is a finding in the report."""
    return VerificationReport.from_json(result(_native.provenance_verify(_fs_path(path))))


def _fs_path(path: str | os.PathLike[str]) -> str:
    """The path as given, refusing one the file system cannot encode (a lone surrogate) with a
    typed error; undecodable names in ``surrogateescape`` form pass through."""
    p = os.fspath(path)
    try:
        os.fsencode(p)
    except UnicodeEncodeError as exc:
        raise ValidationError(
            "invalid_request",
            f"path is not encodable: {exc.reason}",
            (Issue("invalid_request", "$.path", "path is not encodable"),),
        ) from None
    return p


def artifact_digest(kind: str, data: bytes | str | Mapping[str, Any]) -> str:
    """The identity digest an artifact of ``kind`` is listed under: the canonical SHA-256 for a JSON
    kind (duplicate keys are rejected first), the raw-byte SHA-256 for ``file``."""
    digest: str = result(
        _native.artifact_digest(text_arg(kind, "kind", "invalid_value"), as_bytes(data))
    )["sha256"]
    return digest


@dataclass(frozen=True)
class ArtifactSpec:
    """An entry for :func:`build_manifest`. ``depends_on`` names other entries; their digests are
    filled in from the files."""

    name: str
    kind: str
    path: str
    required: bool = True
    depends_on: Sequence[str] = ()


def build_manifest(
    root: str | os.PathLike[str], manifest_id: str, artifacts: Iterable[ArtifactSpec]
) -> dict[str, Any]:
    """A ``dhrithi.manifest/1`` for files under ``root``, digesting each file as it is now.

    The entries (names, kinds, paths, dependencies) are validated before any file is read, so an
    unsafe path raises ``unsafe_path``. Each file is then read exactly as :func:`verify` reads it:
    symbolic links are resolved, and the result must be a regular file inside ``root``. A link that
    leads outside ``root``, a named pipe, a device, a directory or an absent file raises
    :class:`~dhrithi.ValidationError` with code ``invalid_request``, and nothing outside ``root``
    is opened. A link that stays inside ``root`` is digested as the file it names. A ``file`` is
    hashed in fixed-size chunks; a JSON kind is read by the strict reader, so a duplicate key or a
    file over the record bound raises with that reader's code.
    """
    specs = list(artifacts)

    def build(digests: Mapping[str, str]) -> dict[str, Any]:
        entries: list[dict[str, Any]] = []
        for s in specs:
            e: dict[str, Any] = {
                "name": s.name,
                "kind": s.kind,
                "path": s.path,
                "sha256": digests.get(s.name, _PLACEHOLDER),
                "required": s.required,
            }
            if s.depends_on:
                e["depends_on"] = [
                    {"name": d, "sha256": digests.get(d, _PLACEHOLDER)} for d in s.depends_on
                ]
            entries.append(e)
        manifest = {"schema": MANIFEST_SCHEMA, "manifest_id": manifest_id, "artifacts": entries}
        result(_native.provenance_manifest(json.dumps(manifest).encode("ascii")))  # validate
        return manifest

    build({})  # the paths are checked here, before anything is read
    # the verifier's own reading rule, in the core, so the builder and the verifier cannot drift
    sha: list[str] = result(
        _native.provenance_digests(_fs_path(root), [(s.kind, s.path) for s in specs])
    )["sha256"]
    return build({s.name: d for s, d in zip(specs, sha, strict=True)})


_PLACEHOLDER = "0" * 64


def semantic_diff(
    old: bytes | str | Mapping[str, Any],
    new: bytes | str | Mapping[str, Any],
    migration: bytes | str | Mapping[str, Any] | None = None,
) -> SemanticDiff:
    """Compare two bundles rule by rule (see the module documentation)."""
    mig = None if migration is None else as_bytes(migration)
    return SemanticDiff.from_json(result(_native.semantic_diff(as_bytes(old), as_bytes(new), mig)))
