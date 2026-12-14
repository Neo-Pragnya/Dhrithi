//! DHR-PROVENANCE and INT-RELEASE-AC03/AC04: manifest reading, the offline verifier's joins and
//! the semantic release diff.

mod common;

use common::*;
use dhrithi_core::error::Code;
use dhrithi_core::json::{self, Value};
use dhrithi_core::provenance::{self, ArtifactKind, Status};
use std::collections::BTreeMap;
use std::path::PathBuf;

/// An evidence set held in memory: path -> bytes, plus the manifest entries.
#[derive(Default)]
struct Evidence {
    files: BTreeMap<String, Vec<u8>>,
    entries: Vec<Value>,
}

impl Evidence {
    fn add(
        &mut self,
        name: &str,
        kind: ArtifactKind,
        bytes: Vec<u8>,
        deps: &[(&str, &str)],
    ) -> String {
        let path = format!("{name}.json");
        let sha = provenance::artifact_digest(kind, &bytes).unwrap();
        let mut e = json::obj([
            ("name", name.into()),
            ("kind", kind.as_str().into()),
            ("path", path.as_str().into()),
            ("sha256", sha.as_str().into()),
            ("required", Value::Bool(true)),
        ]);
        if !deps.is_empty() {
            let d: Vec<Value> = deps
                .iter()
                .map(|(n, s)| json::obj([("name", (*n).into()), ("sha256", (*s).into())]))
                .collect();
            e = with(&e, "depends_on", Value::Array(d));
        }
        self.entries.push(e);
        self.files.insert(path, bytes);
        sha
    }

    fn manifest_text(&self) -> String {
        json::to_string(&json::obj([
            ("schema", "dhrithi.manifest/1".into()),
            ("manifest_id", "evidence-1".into()),
            ("artifacts", Value::Array(self.entries.clone())),
        ]))
    }

    fn verify(&self) -> provenance::Report {
        let m = provenance::manifest(self.manifest_text().as_bytes()).unwrap();
        provenance::verify(&m, &mut |p| Ok(self.files.get(p).cloned()))
    }
}

fn bytes(v: &Value) -> Vec<u8> {
    json::to_string(v).into_bytes()
}

fn rule_with(bundle: &Value, key: &str, new: Value) -> Value {
    let rule = &bundle.get("rules").unwrap().as_array().unwrap()[0];
    with(bundle, "rules", Value::Array(vec![with(rule, key, new)]))
}

/// Release A (limit 3) and release B (limit 2), each with an instance-specific receipt.
fn two_releases() -> (Evidence, String, String) {
    let mut ev = Evidence::default();
    let a = wire("contract");
    let b = with(
        &rule_with(&a, "limit_inclusive", 2i64.into()),
        "release_id",
        "guide-r8".into(),
    );
    let da = ev.add("bundle-a", ArtifactKind::ContractBundle, bytes(&a), &[]);
    let db = ev.add("bundle-b", ArtifactKind::ContractBundle, bytes(&b), &[]);
    assert_eq!(da, FIXTURE_DIGEST);
    let ra = wire("receipt");
    let rb = with(
        &with(
            &with(&ra, "deployment_id", "guide-canary-02".into()),
            "bundle_sha256",
            db.as_str().into(),
        ),
        "release_id",
        "guide-r8".into(),
    );
    ev.add(
        "receipt-a",
        ArtifactKind::CapabilityReceipt,
        bytes(&ra),
        &[],
    );
    ev.add(
        "receipt-b",
        ArtifactKind::CapabilityReceipt,
        bytes(&rb),
        &[],
    );
    (ev, da, db)
}

fn codes(r: &provenance::Report) -> Vec<&'static str> {
    r.findings.iter().map(|f| f.code).collect()
}

#[test]
fn dhr_provenance_ac01_old_deployment_trace_resolves_its_own_bundle_and_receipt() {
    let (mut ev, da, _db) = two_releases();
    // Uploaded after release B went live: the third attempt of instance A, admissible under A only.
    let d = with(
        &with(
            &with(&wire("decision"), "current", 2i64.into()),
            "action",
            "admit_before_dispatch".into(),
        ),
        "event_id",
        "evt-003".into(),
    );
    ev.add("decision-a3", ArtifactKind::DecisionEvent, bytes(&d), &[]);
    let r = ev.verify();
    assert_eq!(r.status, Status::Verified, "{:?}", r.findings);
    let j = &r.joins[0];
    assert_eq!(j.get("receipt").unwrap().as_str(), Some("receipt-a"));
    assert_eq!(j.get("bundle").unwrap().as_str(), Some(da.as_str()));
    assert_eq!(j.get("limit_inclusive").unwrap().as_int(), Some(3));
    assert_eq!(
        j.get("replayed_action").unwrap().as_str(),
        Some("admit_before_dispatch")
    );
}

#[test]
fn a_decision_without_its_instance_receipt_is_missing_evidence() {
    let (mut ev, _da, db) = two_releases();
    // Instance B never loaded bundle A: no receipt joins, even though both exist.
    let d = with(&wire("decision"), "deployment_id", "guide-canary-02".into());
    ev.add("decision-x", ArtifactKind::DecisionEvent, bytes(&d), &[]);
    let r = ev.verify();
    assert_eq!(r.status, Status::MissingEvidence);
    assert_eq!(codes(&r), ["receipt_missing"]);
    assert_ne!(db, FIXTURE_DIGEST);
}

#[test]
fn a_decision_that_does_not_replay_under_its_bound_rule_is_a_conflict() {
    let (mut ev, _, _) = two_releases();
    let d = with(&wire("decision"), "limit_inclusive", 2i64.into());
    ev.add("decision-bad", ArtifactKind::DecisionEvent, bytes(&d), &[]);
    let r = ev.verify();
    assert_eq!(r.status, Status::IntegrityConflict);
    assert_eq!(codes(&r), ["decision_rule_mismatch"]);
}

/// Open question 20, decided in 0.1.2: the wire bundle (release guide-r7) and the wire receipt with
/// only `release_id` changed to guide-r8 verified before; now it is an `identity_mismatch`.
#[test]
fn a_receipt_or_decision_of_another_release_or_subject_is_an_identity_mismatch() {
    for (field, value) in [("release_id", "guide-r8"), ("subject", "other-agent")] {
        let mut ev = Evidence::default();
        ev.add(
            "bundle",
            ArtifactKind::ContractBundle,
            bytes(&wire("contract")),
            &[],
        );
        let receipt = with(&wire("receipt"), field, value.into());
        ev.add(
            "receipt",
            ArtifactKind::CapabilityReceipt,
            bytes(&receipt),
            &[],
        );
        let r = ev.verify();
        assert_eq!(r.status, Status::IntegrityConflict, "{field}");
        assert_eq!(codes(&r), ["identity_mismatch"], "{field}");
        assert_eq!(r.findings[0].artifact, "receipt");
        assert_eq!(
            r.findings[0].actual.get("field").unwrap().as_str(),
            Some(field)
        );

        let mut ev = Evidence::default();
        ev.add(
            "bundle",
            ArtifactKind::ContractBundle,
            bytes(&wire("contract")),
            &[],
        );
        ev.add(
            "receipt",
            ArtifactKind::CapabilityReceipt,
            bytes(&wire("receipt")),
            &[],
        );
        let decision = with(&wire("decision"), field, value.into());
        ev.add(
            "decision",
            ArtifactKind::DecisionEvent,
            bytes(&decision),
            &[],
        );
        let r = ev.verify();
        assert_eq!(r.status, Status::IntegrityConflict, "{field}");
        assert_eq!(codes(&r), ["identity_mismatch"], "{field}");
        assert_eq!(r.findings[0].artifact, "decision");
        assert_eq!(
            r.joins[0].get("status").unwrap().as_str(),
            Some("integrity_conflict")
        );
    }
}

#[test]
fn dhr_provenance_ac02_changed_rule_under_a_retained_digest_is_detected() {
    // Manifest and receipt both keep the old digest; the bundle file's limit changed 3 -> 2.
    let (mut ev, _, _) = two_releases();
    let changed = rule_with(&wire("contract"), "limit_inclusive", 2i64.into());
    assert!(dhrithi_core::wire::validate(&changed, dhrithi_core::wire::Kind::Contract).is_empty());
    ev.files.insert("bundle-a.json".into(), bytes(&changed));
    let r = ev.verify();
    assert_eq!(r.status, Status::IntegrityConflict);
    assert!(codes(&r).contains(&"digest_mismatch"));
    // The receipt now names a digest that no bundle of its release has.
    assert!(codes(&r).contains(&"receipt_bundle_mismatch"));
}

#[test]
fn dhr_provenance_ac02_regenerated_manifest_still_conflicts_with_the_receipt() {
    // Someone re-digested the changed bundle into the manifest; the receipt kept the old SHA-256.
    let mut ev = Evidence::default();
    let changed = rule_with(&wire("contract"), "limit_inclusive", 2i64.into());
    ev.add(
        "bundle-a",
        ArtifactKind::ContractBundle,
        bytes(&changed),
        &[],
    );
    ev.add(
        "receipt-a",
        ArtifactKind::CapabilityReceipt,
        bytes(&wire("receipt")),
        &[],
    );
    let r = ev.verify();
    assert_eq!(r.status, Status::IntegrityConflict);
    assert_eq!(codes(&r), ["receipt_bundle_mismatch"]);
    let f = &r.findings[0];
    assert_eq!(
        f.expected.get("sha256").unwrap().as_str(),
        Some(FIXTURE_DIGEST)
    );
}

#[test]
fn dhr_provenance_ac03_missing_bundle_reports_its_expected_identity() {
    let (mut ev, da, _) = two_releases();
    ev.files.remove("bundle-a.json");
    let r = ev.verify();
    assert_eq!(r.status, Status::MissingEvidence, "{:?}", r.findings);
    let f = r
        .findings
        .iter()
        .find(|f| f.code == "artifact_missing")
        .unwrap();
    assert_eq!(f.artifact, "bundle-a");
    assert_eq!(
        f.expected.get("sha256").unwrap().as_str(),
        Some(da.as_str())
    );
    assert_eq!(
        f.expected.get("path").unwrap().as_str(),
        Some("bundle-a.json")
    );
    assert!(f.actual == Value::Null);
    // The receipt that needs it reports the same identity from its side.
    let g = r
        .findings
        .iter()
        .find(|f| f.code == "bundle_missing")
        .unwrap();
    assert_eq!(
        g.expected.get("sha256").unwrap().as_str(),
        Some(da.as_str())
    );
}

#[test]
fn missing_and_altered_files_are_reported_separately() {
    let (mut ev, _, _) = two_releases();
    ev.files.remove("bundle-b.json");
    let altered = with(&wire("receipt"), "producer", "other-runtime".into());
    ev.files.insert("receipt-a.json".into(), bytes(&altered));
    let r = ev.verify();
    assert_eq!(r.status, Status::IntegrityConflict);
    let c = codes(&r);
    assert!(
        c.contains(&"artifact_missing") && c.contains(&"digest_mismatch"),
        "{c:?}"
    );
}

#[test]
fn dhr_provenance_ac04_duplicate_key_is_rejected_before_any_digest() {
    let (mut ev, _, _) = two_releases();
    let text = wire_text("receipt").replacen(
        "\"producer\": \"fixture-runtime\",",
        "\"producer\": \"fixture-runtime\", \"producer\": \"other-runtime\",",
        1,
    );
    assert!(text.matches("\"producer\"").count() == 2);
    ev.files.insert("receipt-a.json".into(), text.into_bytes());
    let r = ev.verify();
    assert_eq!(r.status, Status::InvalidEvidence, "{:?}", r.findings);
    let f = &r.findings[0];
    assert_eq!(f.code, "artifact_unreadable");
    assert_eq!(
        f.actual.get("code").unwrap().as_str(),
        Some("duplicate_key")
    );
    assert!(*f.actual.get("sha256").unwrap() == Value::Null);
    let a = r
        .artifacts
        .iter()
        .find(|a| a.get("name").unwrap().as_str() == Some("receipt-a"))
        .unwrap();
    assert!(*a.get("actual_sha256").unwrap() == Value::Null);
    // The artifact digest function refuses it too.
    let raw = r#"{"a":1,"a":2}"#.as_bytes();
    assert_eq!(
        provenance::artifact_digest(ArtifactKind::ContractBundle, raw)
            .unwrap_err()
            .code,
        Code::DuplicateKey
    );
    // ... and so does the manifest reader.
    let m = r#"{"schema":"dhrithi.manifest/1","manifest_id":"m","manifest_id":"n","artifacts":[]}"#;
    assert_eq!(
        provenance::manifest(m.as_bytes()).unwrap_err().code,
        Code::DuplicateKey
    );
}

#[test]
fn manifest_rules_duplicate_names_and_unsafe_paths() {
    let entry = |name: &str, path: &str| {
        format!(
            r#"{{"name":"{name}","kind":"file","path":"{path}","sha256":"{FIXTURE_DIGEST}","required":true}}"#
        )
    };
    let m = |items: &[String]| {
        format!(
            r#"{{"schema":"dhrithi.manifest/1","manifest_id":"m","artifacts":[{}]}}"#,
            items.join(",")
        )
    };
    let e = provenance::manifest(m(&[entry("a", "a.json"), entry("a", "b.json")]).as_bytes())
        .unwrap_err();
    assert_eq!(e.code, Code::DuplicateArtifact);
    for bad in [
        "../x.json",
        "/etc/passwd",
        "a/../../b",
        "C:/x",
        "a\\\\b",
        "a//b",
        "./a",
    ] {
        let e = provenance::manifest(m(&[entry("a", bad)]).as_bytes()).unwrap_err();
        assert_eq!(e.code, Code::UnsafePath, "{bad}");
    }
    let e = provenance::manifest(
        br#"{"schema":"dhrithi.manifest/2","manifest_id":"m","artifacts":[]}"#,
    )
    .unwrap_err();
    assert_eq!(e.code, Code::UnsupportedMajor);
}

#[test]
fn int_release_ac04_incompatible_artifacts_name_the_dependency_and_digest() {
    let (mut ev, da, _) = two_releases();
    let report = b"conformance report: 8/8 pass".to_vec();
    let stale = "0".repeat(64);
    ev.add(
        "gate-report",
        ArtifactKind::File,
        report.clone(),
        &[("bundle-a", &stale)],
    );
    ev.add(
        "gate-report-ok",
        ArtifactKind::File,
        report,
        &[("bundle-a", &da)],
    );
    let r = ev.verify();
    assert_eq!(r.status, Status::IntegrityConflict);
    let f = r
        .findings
        .iter()
        .find(|f| f.code == "dependency_mismatch")
        .unwrap();
    assert_eq!(f.artifact, "gate-report");
    assert_eq!(
        f.expected.get("dependency").unwrap().as_str(),
        Some("bundle-a")
    );
    assert_eq!(
        f.expected.get("sha256").unwrap().as_str(),
        Some(stale.as_str())
    );
    assert_eq!(f.actual.get("sha256").unwrap().as_str(), Some(da.as_str()));
    assert_eq!(
        r.findings.len(),
        1,
        "the compatible artifact is not reported"
    );
}

#[test]
fn int_release_ac03_scope_change_with_the_same_field_names_requires_a_migration() {
    let old = wire("contract");
    let new = rule_with(&old, "scope", "worker".into());
    let (ob, nb) = (bytes(&old), bytes(&new));
    let d = provenance::semantic_diff(&ob, &nb, None).unwrap();
    assert_eq!(
        d.get("status").unwrap().as_str(),
        Some("migration_required")
    );
    let c = &d.get("uncovered").unwrap().as_array().unwrap()[0];
    assert_eq!(c.get("field").unwrap().as_str(), Some("scope"));
    assert_eq!(c.get("to").unwrap().as_str(), Some("worker"));
    // v1 cannot express a worker scope: reported on the new side only.
    assert!(d
        .get("old_v1_issues")
        .unwrap()
        .as_array()
        .unwrap()
        .is_empty());
    assert!(!d
        .get("new_v1_issues")
        .unwrap()
        .as_array()
        .unwrap()
        .is_empty());
    // An explicit migration covering the change and both digests.
    let mig = json::obj([
        ("schema", "dhrithi.migration/1".into()),
        ("from_bundle_sha256", d.get("old_sha256").unwrap().clone()),
        ("to_bundle_sha256", d.get("new_sha256").unwrap().clone()),
        ("reason", "per-worker accounting".into()),
        (
            "changes",
            Value::Array(vec![json::obj([
                ("rule_id", "retrieval-attempt-ceiling".into()),
                ("field", "scope".into()),
                ("from", "root_run".into()),
                ("to", "worker".into()),
            ])]),
        ),
    ]);
    let d2 = provenance::semantic_diff(&ob, &nb, Some(&bytes(&mig))).unwrap();
    assert_eq!(d2.get("status").unwrap().as_str(), Some("migrated"));
    // The same migration for other bundles does not count.
    let other = rule_with(&new, "limit_inclusive", 5i64.into());
    let d3 = provenance::semantic_diff(&ob, &bytes(&other), Some(&bytes(&mig))).unwrap();
    assert_eq!(
        d3.get("status").unwrap().as_str(),
        Some("migration_required")
    );
}

#[test]
fn revisions_need_no_migration() {
    let old = wire("contract");
    let same = provenance::semantic_diff(&bytes(&old), &bytes(&old), None).unwrap();
    assert_eq!(same.get("status").unwrap().as_str(), Some("unchanged"));
    let new = rule_with(&old, "limit_inclusive", 2i64.into());
    let d = provenance::semantic_diff(&bytes(&old), &bytes(&new), None).unwrap();
    assert_eq!(d.get("status").unwrap().as_str(), Some("revised"));
}

#[test]
fn verify_path_reads_only_the_manifest_directory() {
    let (ev, _, _) = two_releases();
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("provenance-dir");
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    for (p, b) in &ev.files {
        std::fs::write(dir.join(p), b).unwrap();
    }
    std::fs::write(dir.join("manifest.json"), ev.manifest_text()).unwrap();
    let r = provenance::verify_path(&dir).unwrap();
    assert_eq!(r.status, Status::Verified, "{:?}", r.findings);
    std::fs::remove_file(dir.join("bundle-b.json")).unwrap();
    let r = provenance::verify_path(&dir.join("manifest.json")).unwrap();
    assert_eq!(r.status, Status::MissingEvidence);
}

/// A reader that records how much each read asked for.
struct Recording {
    data: Vec<u8>,
    at: usize,
    largest: usize,
    reads: usize,
}

impl std::io::Read for Recording {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        self.largest = self.largest.max(buf.len());
        self.reads += 1;
        let n = buf.len().min(self.data.len() - self.at);
        buf[..n].copy_from_slice(&self.data[self.at..self.at + n]);
        self.at += n;
        Ok(n)
    }
}

fn patterned(n: usize) -> Vec<u8> {
    (0..n)
        .map(|i| u8::try_from(i * 31 % 251).unwrap())
        .collect()
}

#[test]
fn file_artifacts_are_hashed_in_fixed_size_chunks() {
    let data = patterned(3 * provenance::FILE_CHUNK_BYTES + 17);
    let mut r = Recording {
        data: data.clone(),
        at: 0,
        largest: 0,
        reads: 0,
    };
    let d = provenance::file_digest(&mut r).unwrap();
    assert_eq!(d, json::sha256_hex(&data));
    assert_eq!(
        d,
        provenance::artifact_digest(ArtifactKind::File, &data).unwrap()
    );
    assert!(r.largest <= provenance::FILE_CHUNK_BYTES, "{}", r.largest);
    assert!(r.reads >= 4, "{}", r.reads);
}

fn file_manifest(path: &str, kind: ArtifactKind, sha: &str) -> String {
    json::to_string(&json::obj([
        ("schema", "dhrithi.manifest/1".into()),
        ("manifest_id", "m".into()),
        (
            "artifacts",
            Value::Array(vec![json::obj([
                ("name", "a".into()),
                ("kind", kind.as_str().into()),
                ("path", path.into()),
                ("sha256", sha.into()),
                ("required", Value::Bool(true)),
            ])]),
        ),
    ]))
}

/// The report from the directory equals the report from the same bytes held in memory.
fn same_on_disk_and_in_memory(name: &str, kind: ArtifactKind, data: &[u8], sha: &str) {
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("a.bin"), data).unwrap();
    let text = file_manifest("a.bin", kind, sha);
    std::fs::write(dir.join("manifest.json"), &text).unwrap();
    let on_disk = provenance::verify_path(&dir).unwrap();
    let m = provenance::manifest(text.as_bytes()).unwrap();
    let in_memory = provenance::verify(&m, &mut |_| Ok(Some(data.to_vec())));
    assert_eq!(
        json::to_string(&on_disk.to_value()),
        json::to_string(&in_memory.to_value())
    );
}

#[test]
fn a_file_artifact_larger_than_a_chunk_verifies_with_identical_results() {
    let data = patterned(5 * provenance::FILE_CHUNK_BYTES + 3);
    let sha = json::sha256_hex(&data);
    same_on_disk_and_in_memory("chunked-ok", ArtifactKind::File, &data, &sha);
    same_on_disk_and_in_memory("chunked-bad", ArtifactKind::File, &data, &"0".repeat(64));
}

#[test]
fn a_json_artifact_over_the_record_bound_is_refused_with_the_strict_reader_message() {
    let pad = "x".repeat(json::Limits::RECORD.max_bytes);
    let data = format!("{{\"a\":\"{pad}\"}}").into_bytes();
    same_on_disk_and_in_memory(
        "json-too-large",
        ArtifactKind::ContractBundle,
        &data,
        &"0".repeat(64),
    );
}

#[test]
fn digests_under_names_the_bytes_verify_path_reads() {
    // The builder's digests, written into a manifest, verify: one reading rule for both.
    let (ev, _, _) = two_releases();
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("digests-under");
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let big = patterned(2 * provenance::FILE_CHUNK_BYTES + 5);
    std::fs::write(dir.join("big.bin"), &big).unwrap();
    for (p, b) in &ev.files {
        std::fs::write(dir.join(p), b).unwrap();
    }
    let m = provenance::manifest(ev.manifest_text().as_bytes()).unwrap();
    let mut entries: Vec<(ArtifactKind, &str)> = m
        .artifacts
        .iter()
        .map(|a| (a.kind, a.path.as_str()))
        .collect();
    entries.push((ArtifactKind::File, "big.bin"));
    let d = provenance::digests_under(&dir, &entries).unwrap();
    let declared: Vec<&str> = m.artifacts.iter().map(|a| a.sha256.as_str()).collect();
    assert_eq!(&d[..declared.len()], &declared[..]);
    assert_eq!(d[declared.len()], json::sha256_hex(&big));
}

#[cfg(unix)]
#[test]
fn digests_under_refuses_what_verify_path_refuses() {
    let base = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("digests-under-refuse");
    let _ = std::fs::remove_dir_all(&base);
    let dir = base.join("root");
    std::fs::create_dir_all(dir.join("sub")).unwrap();
    std::fs::write(base.join("outside.txt"), b"secret\n").unwrap();
    std::os::unix::fs::symlink("../outside.txt", dir.join("link.txt")).unwrap();
    std::fs::write(dir.join("dup.json"), br#"{"a":1,"a":2}"#).unwrap();
    let refused = |kind, path: &str| provenance::digests_under(&dir, &[(kind, path)]).unwrap_err();
    for (path, code, words) in [
        ("link.txt", Code::InvalidRequest, "outside"),
        ("sub", Code::InvalidRequest, "not a regular file"),
        ("absent.txt", Code::InvalidRequest, "no such file"),
        ("../outside.txt", Code::UnsafePath, "inside the root"),
    ] {
        let e = refused(ArtifactKind::File, path);
        assert_eq!(e.code, code, "{path}");
        assert!(e.message.contains(words), "{path}: {}", e.message);
    }
    let e = refused(ArtifactKind::ContractBundle, "dup.json");
    assert_eq!(e.code, Code::DuplicateKey);
    let e = provenance::digests_under(&base.join("nowhere"), &[]).unwrap_err();
    assert_eq!(e.code, Code::InvalidRequest);
}
