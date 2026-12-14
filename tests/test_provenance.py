"""DHR-PROVENANCE and INT-RELEASE-AC03/AC04 through the Python package and the CLI.

Evidence is written to a fresh directory; verification runs from a different working directory and
is given only the manifest path, so a dependence on the developer's paths or the network shows up.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi import (
    ArtifactSpec,
    DiffStatus,
    VerificationStatus,
    build_manifest,
    cli,
    semantic_diff,
    verify,
)
from tests.fixtures import FIXTURE_DIGEST, REPO, wire, wire_text


def write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value, indent=2), "utf-8")


def evidence(root: Path) -> dict[str, Any]:
    """Release A (limit 3) and B (limit 2), one receipt per instance, an old trace from A and a gate
    report built against bundle A."""
    a = wire("contract")
    b = wire("contract")
    b["release_id"] = "guide-r8"
    b["rules"][0]["limit_inclusive"] = 2
    write(root / "bundles/a.json", a)
    write(root / "bundles/b.json", b)
    ra = wire("receipt")
    rb = dict(ra, deployment_id="guide-canary-02", release_id="guide-r8")
    rb["bundle_sha256"] = dhrithi.content_digest(b)
    write(root / "receipts/a.json", ra)
    write(root / "receipts/b.json", rb)
    d = dict(wire("decision"), current=2, action="admit_before_dispatch", event_id="evt-003")
    write(root / "events/a3.json", d)
    write(root / "reports/gate.txt", "8/8 pass\n")
    m = build_manifest(
        root,
        "evidence-r8",
        [
            ArtifactSpec("bundle-a", "contract_bundle", "bundles/a.json"),
            ArtifactSpec("bundle-b", "contract_bundle", "bundles/b.json"),
            ArtifactSpec("receipt-a", "capability_receipt", "receipts/a.json"),
            ArtifactSpec("receipt-b", "capability_receipt", "receipts/b.json"),
            ArtifactSpec("trace-a3", "decision_event", "events/a3.json"),
            ArtifactSpec("gate-report", "file", "reports/gate.txt", depends_on=("bundle-a",)),
        ],
    )
    write(root / "manifest.json", m)
    return m


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    r = tmp_path / "evidence"
    evidence(r)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    return r


def test_dhr_provenance_ac01_old_trace_is_judged_by_its_own_deployment(root: Path) -> None:
    """DHR-PROVENANCE-AC01: a trace of the old deployment uploaded after release B went live
    resolves the old bundle digest and the instance-specific receipt, and replays under limit 3."""
    r = verify(root / "manifest.json")
    assert r.status is VerificationStatus.VERIFIED, r.findings
    (j,) = r.joins
    assert j["receipt"] == "receipt-a"
    assert j["bundle"] == FIXTURE_DIGEST
    assert j["limit_inclusive"] == 3
    assert j["replayed_action"] == j["recorded_action"] == "admit_before_dispatch"
    assert cli.main(["verify", str(root)]) == 0


def test_dhr_provenance_ac02_changed_rule_with_retained_digest(root: Path) -> None:
    """DHR-PROVENANCE-AC02: the bundle's limit changes 3 -> 2 while manifest and receipt keep the
    old SHA-256; both files still satisfy their schemas, and verification reports a conflict."""
    a = wire("contract")
    a["rules"][0]["limit_inclusive"] = 2
    assert dhrithi.validate(a).valid
    write(root / "bundles/a.json", a)
    r = verify(root)
    assert r.status is VerificationStatus.INTEGRITY_CONFLICT
    assert "digest_mismatch" in r.codes()
    assert "receipt_bundle_mismatch" in r.codes()
    assert cli.main(["verify", str(root / "manifest.json")]) == 1


def test_dhr_provenance_ac03_missing_bundle_names_its_expected_identity(root: Path) -> None:
    """DHR-PROVENANCE-AC03: an absent required bundle is missing evidence carrying its expected
    name, kind, path and digest, distinct from an integrity failure."""
    (root / "bundles/a.json").unlink()
    r = verify(root)
    assert r.status is VerificationStatus.MISSING_EVIDENCE
    f = next(f for f in r.findings if f.code == "artifact_missing")
    assert f.expected == {
        "name": "bundle-a",
        "kind": "contract_bundle",
        "path": "bundles/a.json",
        "sha256": FIXTURE_DIGEST,
    }
    assert f.actual is None
    assert cli.main(["verify", str(root)]) == 3


def test_dhr_provenance_ac04_duplicate_key_rejected_before_digest(root: Path) -> None:
    """DHR-PROVENANCE-AC04: a duplicate key in an artifact's original bytes is rejected by the
    strict reader; no digest is computed or reported for it."""
    text = wire_text("receipt").replace(
        '"producer": "fixture-runtime",',
        '"producer": "fixture-runtime", "producer": "other-runtime",',
        1,
    )
    write(root / "receipts/a.json", text)
    r = verify(root)
    assert r.status is VerificationStatus.INVALID_EVIDENCE
    f = r.findings[0]
    assert f.code == "artifact_unreadable"
    assert f.actual == {"code": "duplicate_key", "sha256": None}
    entry = next(a for a in r.artifacts if a["name"] == "receipt-a")
    assert entry["actual_sha256"] is None
    with pytest.raises(dhrithi.ValidationError) as e:
        dhrithi.artifact_digest("capability_receipt", text)
    assert e.value.code == "duplicate_key"


def test_missing_and_altered_files_are_separate_findings(root: Path) -> None:
    (root / "bundles/b.json").unlink()
    write(root / "reports/gate.txt", "7/8 pass\n")
    r = verify(root)
    assert r.status is VerificationStatus.INTEGRITY_CONFLICT
    assert {"artifact_missing", "digest_mismatch"} <= set(r.codes())


def test_int_release_ac04_incompatible_artifacts_name_dependency_and_digest(root: Path) -> None:
    """INT-RELEASE-AC04: a gate report built against an older bundle-a is reported with the
    dependency name, the digest it expected and the digest found."""
    m = json.loads((root / "manifest.json").read_text())
    gate = next(a for a in m["artifacts"] if a["name"] == "gate-report")
    gate["depends_on"][0]["sha256"] = "a" * 64
    write(root / "manifest.json", m)
    r = verify(root)
    assert r.status is VerificationStatus.INTEGRITY_CONFLICT
    (f,) = r.findings
    assert (f.code, f.artifact) == ("dependency_mismatch", "gate-report")
    assert f.expected == {"dependency": "bundle-a", "sha256": "a" * 64}
    assert f.actual == {"dependency": "bundle-a", "sha256": FIXTURE_DIGEST}


def test_int_release_ac03_scope_change_requires_explicit_migration(tmp_path: Path) -> None:
    """INT-RELEASE-AC03: a release changes a rule's scope with every JSON field name unchanged;
    the diff flags it and only an explicit migration for exactly these bundles clears it."""
    old = wire("contract")
    new = wire("contract")
    new["rules"][0]["scope"] = "worker"
    d = semantic_diff(old, new)
    assert d.status is DiffStatus.MIGRATION_REQUIRED
    assert [(c["field"], c["from"], c["to"]) for c in d.uncovered] == [
        ("scope", "root_run", "worker")
    ]
    assert d.new_v1_issues and not d.old_v1_issues
    mig = {
        "schema": "dhrithi.migration/1",
        "from_bundle_sha256": d.old_sha256,
        "to_bundle_sha256": d.new_sha256,
        "changes": [
            {
                "rule_id": "retrieval-attempt-ceiling",
                "field": "scope",
                "from": "root_run",
                "to": "worker",
            }
        ],
    }
    assert semantic_diff(old, new, mig).status is DiffStatus.MIGRATED
    write(tmp_path / "old.json", old)
    write(tmp_path / "new.json", new)
    write(tmp_path / "mig.json", mig)
    assert cli.main(["diff", str(tmp_path / "old.json"), str(tmp_path / "new.json")]) == 1
    args = ["diff", str(tmp_path / "old.json"), str(tmp_path / "new.json")]
    assert cli.main([*args, "--migration", str(tmp_path / "mig.json")]) == 0


def test_bad_manifest_is_an_input_error(tmp_path: Path) -> None:
    write(
        tmp_path / "manifest.json",
        {
            "schema": "dhrithi.manifest/1",
            "manifest_id": "m",
            "artifacts": [
                {
                    "name": "a",
                    "kind": "file",
                    "path": "../outside",
                    "sha256": "0" * 64,
                    "required": True,
                }
            ],
        },
    )
    with pytest.raises(dhrithi.ValidationError) as e:
        verify(tmp_path)
    assert e.value.code == "unsafe_path"
    assert cli.main(["verify", str(tmp_path)]) == 2
    assert cli.main(["verify", str(tmp_path / "nowhere")]) == 2
    assert os.path.isdir(tmp_path)


def _file_manifest(root: Path, path: str, digest: str) -> None:
    write(
        root / "manifest.json",
        {
            "schema": "dhrithi.manifest/1",
            "manifest_id": "m",
            "artifacts": [
                {"name": "a", "kind": "file", "path": path, "sha256": digest, "required": True}
            ],
        },
    )


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
def test_verify_never_reads_through_a_symlink_that_leaves_the_directory(tmp_path: Path) -> None:
    """A link inside the evidence directory that points outside it is not followed: the file it
    names is never read, so its digest cannot verify."""
    secret = tmp_path / "outside.txt"
    secret.write_bytes(b"outside the evidence directory\n")
    root = tmp_path / "evidence"
    root.mkdir()
    (root / "link.txt").symlink_to(secret)
    (root / "dir").symlink_to(tmp_path, target_is_directory=True)
    for path in ("link.txt", "dir/outside.txt"):
        _file_manifest(root, path, dhrithi.artifact_digest("file", secret.read_bytes()))
        r = verify(root)
        assert r.status is not VerificationStatus.VERIFIED, path
        assert r.codes() == ["artifact_unreadable"], path
        assert "outside" in r.findings[0].message


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
def test_verify_follows_a_symlink_that_stays_inside_the_directory(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    (root / "real").mkdir(parents=True)
    (root / "real/gate.txt").write_bytes(b"8/8 pass\n")
    (root / "link.txt").symlink_to(root / "real/gate.txt")
    _file_manifest(root, "link.txt", dhrithi.artifact_digest("file", b"8/8 pass\n"))
    assert verify(root).status is VerificationStatus.VERIFIED


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_verify_does_not_open_a_named_pipe(tmp_path: Path) -> None:
    """A FIFO named by the manifest would block a plain read forever; it is reported unreadable."""
    root = tmp_path / "evidence"
    root.mkdir()
    os.mkfifo(root / "pipe")
    _file_manifest(root, "pipe", "0" * 64)
    r = verify(root)
    assert r.codes() == ["artifact_unreadable"]


def _identity_folder(
    root: Path, receipt: dict[str, Any], decision: dict[str, Any] | None = None
) -> Path:
    """The wire bundle (release guide-r7) with the given receipt and, optionally, a decision."""
    write(root / "bundle.json", wire("contract"))
    write(root / "receipt.json", receipt)
    specs = [
        ArtifactSpec("bundle", "contract_bundle", "bundle.json"),
        ArtifactSpec("receipt", "capability_receipt", "receipt.json"),
    ]
    if decision is not None:
        write(root / "decision.json", decision)
        specs.append(ArtifactSpec("decision", "decision_event", "decision.json"))
    write(root / "manifest.json", build_manifest(root, "m", specs))
    return root


IDENTITY_CHANGES = [
    ("release_id", "guide-r8", "guide-r7"),
    ("subject", "other-agent", "guide-agent"),
]


@pytest.mark.parametrize(("field", "value", "bundle_value"), IDENTITY_CHANGES)
def test_verify_reports_identity_mismatch_for_a_receipt_of_another_release_or_subject(
    tmp_path: Path, field: str, value: str, bundle_value: str
) -> None:
    """Open question 20, decided in 0.1.2: a receipt that names the guide-r7 bundle's digest but
    says another release (the smallest input: only ``release_id`` changed to guide-r8) or another
    subject is an ``identity_mismatch`` integrity conflict, on the same field ``assess_coverage``
    reports for the pair. Before 0.1.2 this folder verified with no findings."""
    receipt = dict(wire("receipt"), **{field: value})
    r = verify(_identity_folder(tmp_path, receipt))
    assert r.status is VerificationStatus.INTEGRITY_CONFLICT
    assert r.codes() == ["identity_mismatch"]
    f = r.findings[0]
    assert f.status is VerificationStatus.INTEGRITY_CONFLICT
    assert f.artifact == "receipt"
    assert f.expected == {
        "kind": "contract_bundle",
        "name": "bundle",
        "sha256": FIXTURE_DIGEST,
        "field": field,
        "value": bundle_value,
    }
    assert f.actual == {"field": field, "value": value}
    assert [a["status"] for a in r.artifacts] == ["verified", "integrity_conflict"]
    assert r.joins == ()
    cov = dhrithi.assess_coverage(wire("contract"), receipt, receipt["deployment_id"])
    assert [(x.code, x.field) for x in cov.reasons] == [("identity_mismatch", field)]
    assert cli.main(["verify", str(tmp_path / "manifest.json")]) == 1


def test_verify_reports_every_identity_field_that_differs(tmp_path: Path) -> None:
    """A receipt that differs in both subject and release gets one finding per field, in the
    order coverage lists them (subject, then release_id)."""
    receipt = dict(wire("receipt"), subject="other-agent", release_id="guide-r8")
    r = verify(_identity_folder(tmp_path, receipt))
    assert r.codes() == ["identity_mismatch", "identity_mismatch"]
    assert [f.actual["field"] for f in r.findings if f.actual is not None] == [
        "subject",
        "release_id",
    ]


@pytest.mark.parametrize(("field", "value", "bundle_value"), IDENTITY_CHANGES)
def test_verify_reports_identity_mismatch_for_a_decision_of_another_release_or_subject(
    tmp_path: Path, field: str, value: str, bundle_value: str
) -> None:
    """A decision whose deployment and bundle digest join to a matching receipt and bundle, but
    whose own ``release_id`` or ``subject`` differs from that bundle's, is an
    ``identity_mismatch`` and its join is an integrity conflict. The replay is still reported."""
    decision = dict(wire("decision"), **{field: value})
    r = verify(_identity_folder(tmp_path, wire("receipt"), decision))
    assert r.status is VerificationStatus.INTEGRITY_CONFLICT
    assert r.codes() == ["identity_mismatch"]
    f = r.findings[0]
    assert f.artifact == "decision"
    assert f.expected["field"] == field and f.expected["value"] == bundle_value
    assert f.actual == {"field": field, "value": value}
    (join,) = r.joins
    assert join["status"] == "integrity_conflict"
    assert join["receipt"] == "receipt" and join["bundle"] == FIXTURE_DIGEST
    assert join["replayed_action"] == join["recorded_action"]


def test_verify_still_verifies_when_receipt_and_decision_match_their_bundle(
    tmp_path: Path,
) -> None:
    """The control: the same folder with the wire receipt and decision unchanged verifies."""
    r = verify(_identity_folder(tmp_path, wire("receipt"), wire("decision")))
    assert r.status is VerificationStatus.VERIFIED
    assert r.codes() == []
    assert [j["status"] for j in r.joins] == ["verified"]


def test_build_manifest_checks_paths_before_reading_any_file(tmp_path: Path) -> None:
    """An unsafe or missing path is a typed error, and nothing outside the root is read."""
    root = tmp_path / "evidence"
    root.mkdir()
    (tmp_path / "outside.txt").write_text("x")
    with pytest.raises(dhrithi.ValidationError) as e:
        build_manifest(root, "m", [ArtifactSpec("a", "file", "../outside.txt")])
    assert e.value.code == "unsafe_path"
    with pytest.raises(dhrithi.ValidationError) as e:
        build_manifest(root, "m", [ArtifactSpec("a", "file", "absent.txt")])
    assert e.value.code == "invalid_request"


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
def test_build_manifest_never_reads_through_a_symlink_that_leaves_the_root(tmp_path: Path) -> None:
    """``build_manifest`` applies the verifier's rule: a link inside the root that resolves outside
    it is refused, and the file it names is never digested."""
    (tmp_path / "outside.txt").write_bytes(b"secret\n")
    root = tmp_path / "root"
    (root / "reports").mkdir(parents=True)
    (root / "reports/link.txt").symlink_to("../../outside.txt")
    (root / "dir").symlink_to(tmp_path, target_is_directory=True)
    for path in ("reports/link.txt", "dir/outside.txt"):
        with pytest.raises(dhrithi.ValidationError) as e:
            build_manifest(root, "x", [ArtifactSpec("link", "file", path)])
        assert e.value.code == "invalid_request", path
        assert "outside" in str(e.value), path
        assert dhrithi.artifact_digest("file", b"secret\n") not in str(e.value)


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need privileges on Windows")
def test_build_manifest_follows_a_symlink_that_stays_inside_the_root(tmp_path: Path) -> None:
    """A link that resolves inside the root is digested as its target, as ``verify`` reads it."""
    root = tmp_path / "evidence"
    (root / "real").mkdir(parents=True)
    (root / "real/gate.txt").write_bytes(b"8/8 pass\n")
    (root / "link.txt").symlink_to(root / "real/gate.txt")
    m = build_manifest(root, "m", [ArtifactSpec("a", "file", "link.txt")])
    assert m["artifacts"][0]["sha256"] == dhrithi.artifact_digest("file", b"8/8 pass\n")
    write(root / "manifest.json", m)
    assert verify(root).status is VerificationStatus.VERIFIED


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_build_manifest_does_not_open_a_named_pipe_or_a_directory(tmp_path: Path) -> None:
    """A FIFO would block a plain read forever; it and a directory are refused, not opened."""
    root = tmp_path / "evidence"
    (root / "sub").mkdir(parents=True)
    os.mkfifo(root / "pipe")
    for path in ("pipe", "sub"):
        with pytest.raises(dhrithi.ValidationError) as e:
            build_manifest(root, "m", [ArtifactSpec("a", "file", path)])
        assert e.value.code == "invalid_request", path
        assert "not a regular file" in str(e.value), path


def test_build_manifest_digests_a_file_larger_than_the_hash_chunk_like_artifact_digest(
    tmp_path: Path,
) -> None:
    """The builder hashes a ``file`` in the verifier's fixed-size chunks; the digest is the whole
    file's, and a JSON artifact over the record bound is refused with ``input_too_large``."""
    import hashlib

    root = tmp_path / "evidence"
    root.mkdir()
    data = bytes(i * 31 % 251 for i in range(3 * 65536 + 17))
    (root / "big.bin").write_bytes(data)
    (root / "bundle.json").write_text(wire_text("contract"), "utf-8")
    (root / "huge.json").write_bytes(b'{"a":"' + b"x" * (1 << 20) + b'"}')
    m = build_manifest(
        root,
        "m",
        [
            ArtifactSpec("big", "file", "big.bin"),
            ArtifactSpec("bundle", "contract_bundle", "bundle.json"),
        ],
    )
    assert [a["sha256"] for a in m["artifacts"]] == [
        hashlib.sha256(data).hexdigest(),
        FIXTURE_DIGEST,
    ]
    with pytest.raises(dhrithi.ValidationError) as e:
        build_manifest(root, "m", [ArtifactSpec("huge", "contract_bundle", "huge.json")])
    assert e.value.code == "input_too_large"


def test_a_file_artifact_larger_than_the_hash_chunk_verifies_with_the_same_digest(
    tmp_path: Path,
) -> None:
    """``verify`` hashes a file artifact in fixed-size chunks; the digest is the whole file's."""
    import hashlib

    root = tmp_path / "evidence"
    root.mkdir()
    data = bytes(i * 31 % 251 for i in range(3 * 65536 + 17))
    (root / "big.bin").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    assert dhrithi.artifact_digest("file", data) == digest
    _file_manifest(root, "big.bin", digest)
    assert verify(root).status is VerificationStatus.VERIFIED
    _file_manifest(root, "big.bin", "0" * 64)
    r = verify(root)
    assert r.codes() == ["digest_mismatch"]
    assert digest in r.findings[0].message


@pytest.mark.parametrize(
    "folder",
    ["examples/evidence/audit", "acceptance/fixtures/projects/ledger/evidence"],
)
def test_shipped_evidence_folders_still_verify_with_the_identity_check(folder: str) -> None:
    """Open question 20: the identity check adds no finding to an evidence folder that verified
    before 0.1.2. Every shipped folder with a manifest still verifies with no findings."""
    r = verify(REPO / folder)
    assert r.status is VerificationStatus.VERIFIED, r.findings
    assert r.codes() == []
