//! DHR-PROVENANCE: the evidence manifest (`dhrithi.manifest/1`), the deployment-receipt join and
//! the offline verifier; INT-RELEASE-AC03/AC04: semantic release diffs and dependency digests.
//!
//! A manifest lists artifacts by name, kind, relative path and SHA-256. The verifier reads only the
//! manifest and the files it names (no network, no other paths) and reports, per artifact and per
//! join, one of four outcomes, kept distinct so a maintainer knows whether to repair an archive or
//! investigate contradictory evidence:
//!
//! - **verified** — the bytes match the declared identity and every join holds;
//! - **missing_evidence** — a required artifact, or the receipt or bundle a join needs, is absent;
//!   the finding carries the expected identity;
//! - **invalid_evidence** — an artifact cannot be read under the strict profile (for example a
//!   duplicate key, rejected before any digest is computed) or is not a valid v1 record;
//! - **integrity_conflict** — present evidence contradicts itself: a digest differs from the
//!   declared one, a receipt names a digest no bundle of its release has, a receipt or decision
//!   names a bundle of another subject or release (`identity_mismatch`), a decision does not
//!   replay under the rule of the bundle its deployment loaded, or a dependency digest differs.
//!
//! The overall status is the worst one, in the order integrity_conflict, invalid_evidence,
//! missing_evidence, verified.
//!
//! Digests: a JSON artifact (bundle, receipt, decision) is identified by the SHA-256 of its
//! canonical bytes (the same digest a receipt's `bundle_sha256` uses); a `file` artifact by the
//! SHA-256 of its raw bytes.

use crate::admission;
use crate::error::{Code, Error, Issue, Result};
use crate::json::{self, Limits, Value};
use crate::wire::{self, Fields, Kind};
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

/// Schema of an evidence manifest.
pub const MANIFEST_SCHEMA: &str = "dhrithi.manifest/1";
/// Schema of an explicit release migration record.
pub const MIGRATION_SCHEMA: &str = "dhrithi.migration/1";

const MANIFEST_FIELDS: &[&str] = &["schema", "manifest_id", "artifacts"];
const ARTIFACT_FIELDS: &[&str] = &["name", "kind", "path", "sha256", "required", "depends_on"];
const DEPENDENCY_FIELDS: &[&str] = &["name", "sha256"];
const KIND_NAMES: [&str; 4] = [
    "contract_bundle",
    "capability_receipt",
    "decision_event",
    "file",
];

/// What an artifact is, which decides how it is digested and checked.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ArtifactKind {
    /// A `dhrithi.contract/1` bundle (canonical digest).
    ContractBundle,
    /// A `dhrithi.receipt/1` deployment receipt (canonical digest).
    CapabilityReceipt,
    /// A `dhrithi.decision/1` event (canonical digest).
    DecisionEvent,
    /// Any other file (raw-byte digest), e.g. a test report or lockfile.
    File,
}

impl ArtifactKind {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            ArtifactKind::ContractBundle => "contract_bundle",
            ArtifactKind::CapabilityReceipt => "capability_receipt",
            ArtifactKind::DecisionEvent => "decision_event",
            ArtifactKind::File => "file",
        }
    }

    /// Parse a wire string.
    pub fn from_name(s: &str) -> Option<Self> {
        Some(match s {
            "contract_bundle" => ArtifactKind::ContractBundle,
            "capability_receipt" => ArtifactKind::CapabilityReceipt,
            "decision_event" => ArtifactKind::DecisionEvent,
            "file" => ArtifactKind::File,
            _ => return None,
        })
    }

    fn wire_kind(self) -> Option<Kind> {
        match self {
            ArtifactKind::ContractBundle => Some(Kind::Contract),
            ArtifactKind::CapabilityReceipt => Some(Kind::Receipt),
            ArtifactKind::DecisionEvent => Some(Kind::Decision),
            ArtifactKind::File => None,
        }
    }
}

/// A dependency of an artifact: another manifest artifact that must have this digest.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Dependency {
    /// Name of the artifact depended on.
    pub name: String,
    /// The digest the dependent artifact was built or tested against.
    pub sha256: String,
}

/// One manifest entry.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Artifact {
    /// Unique name within the manifest.
    pub name: String,
    /// Kind.
    pub kind: ArtifactKind,
    /// Path relative to the manifest's directory (forward slashes, no `..`).
    pub path: String,
    /// Declared digest.
    pub sha256: String,
    /// A required artifact that is absent makes the evidence incomplete.
    pub required: bool,
    /// Artifacts this one was built or tested against.
    pub depends_on: Vec<Dependency>,
}

/// A validated `dhrithi.manifest/1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Manifest {
    /// Manifest identifier.
    pub manifest_id: String,
    /// Artifacts in manifest order.
    pub artifacts: Vec<Artifact>,
}

/// A relative path that stays inside the manifest's directory.
pub fn is_safe_path(p: &str) -> bool {
    !p.is_empty()
        && p.len() <= 1024
        && p.is_ascii()
        && !p.starts_with('/')
        && !p.contains('\\')
        && !p.contains(':')
        && p.split('/')
            .all(|c| !c.is_empty() && c != "." && c != ".." && c.bytes().all(|b| b >= 0x20))
}

/// Read and validate a manifest from its raw bytes. Duplicate keys and every other strict-profile
/// violation are rejected while reading; repeated artifact names give `duplicate_artifact`, unsafe
/// paths `unsafe_path`, and a dependency on an unknown name `invalid_value`.
pub fn manifest(raw: &[u8]) -> Result<Manifest> {
    let text = std::str::from_utf8(raw).map_err(|e| {
        Error::at(
            Code::InvalidJson,
            "$",
            format!("manifest is not UTF-8: {e}"),
        )
    })?;
    let v = json::parse_with(text, Limits::RECORD)?;
    manifest_value(&v)
}

/// Validate a parsed manifest.
pub fn manifest_value(v: &Value) -> Result<Manifest> {
    if let Some(issue) = wire::check_major(v, MANIFEST_SCHEMA, "$") {
        return Err(Error::from_issues(
            "unsupported manifest schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, "$", MANIFEST_FIELDS, &mut is)?;
        let manifest_id = f.ident("manifest_id", &mut is).map(str::to_owned);
        let items = f.array("artifacts", &mut is)?;
        let mut artifacts = Vec::with_capacity(items.len());
        let mut names = BTreeSet::new();
        for (i, item) in items.iter().enumerate() {
            let path = f.item_path("artifacts", i);
            let Some(a) = artifact(item, &path, &mut is) else {
                continue;
            };
            if !names.insert(a.name.clone()) {
                is.push(Issue::new(
                    Code::DuplicateArtifact,
                    format!("{path}.name"),
                    format!("artifact name {:?} appears more than once", a.name),
                ));
            }
            artifacts.push(a);
        }
        for (i, a) in artifacts.iter().enumerate() {
            for (j, d) in a.depends_on.iter().enumerate() {
                if !names.contains(&d.name) {
                    is.push(Issue::new(
                        Code::InvalidValue,
                        format!("$.artifacts[{i}].depends_on[{j}].name"),
                        format!(
                            "dependency {:?} is not an artifact of this manifest",
                            d.name
                        ),
                    ));
                }
            }
        }
        Some(Manifest {
            manifest_id: manifest_id?,
            artifacts,
        })
    })();
    match out {
        Some(m) if is.is_empty() => Ok(m),
        _ => Err(Error::from_issues(
            format!("not a valid {MANIFEST_SCHEMA} record"),
            is,
        )),
    }
}

fn artifact(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<Artifact> {
    let f = Fields::open(v, path, ARTIFACT_FIELDS, is)?;
    let name = f.ident("name", is).map(str::to_owned);
    let kind = f
        .one_of("kind", &KIND_NAMES, is)
        .and_then(ArtifactKind::from_name);
    let rel = f.string("path", is).map(str::to_owned);
    if let Some(p) = &rel {
        if !is_safe_path(p) {
            is.push(Issue::new(
                Code::UnsafePath,
                format!("{path}.path"),
                format!("{p:?} must be a relative path inside the manifest directory (no '..', no absolute path)"),
            ));
        }
    }
    let sha256 = f.digest("sha256", is).map(str::to_owned);
    let required = match f.required("required", is) {
        Some(Value::Bool(b)) => Some(*b),
        Some(other) => {
            is.push(Issue::new(
                Code::InvalidType,
                format!("{path}.required"),
                format!("expected a boolean, found {}", other.type_name()),
            ));
            None
        }
        None => None,
    };
    let mut depends_on = Vec::new();
    if let Some(dv) = v.get("depends_on") {
        match dv.as_array() {
            Some(items) => {
                for (j, d) in items.iter().enumerate() {
                    let dp = format!("{path}.depends_on[{j}]");
                    if let Some(df) = Fields::open(d, &dp, DEPENDENCY_FIELDS, is) {
                        let n = df.ident("name", is);
                        let s = df.digest("sha256", is);
                        if let (Some(n), Some(s)) = (n, s) {
                            depends_on.push(Dependency {
                                name: n.to_owned(),
                                sha256: s.to_owned(),
                            });
                        }
                    }
                }
            }
            None => is.push(Issue::new(
                Code::InvalidType,
                format!("{path}.depends_on"),
                format!("expected an array, found {}", dv.type_name()),
            )),
        }
    }
    Some(Artifact {
        name: name?,
        kind: kind?,
        path: rel.filter(|p| is_safe_path(p))?,
        sha256: sha256?,
        required: required?,
        depends_on,
    })
}

/// The identity digest of an artifact's bytes: canonical SHA-256 for a JSON kind (rejecting
/// duplicate keys and other profile violations before any digest), raw SHA-256 for `file`.
pub fn artifact_digest(kind: ArtifactKind, raw: &[u8]) -> Result<String> {
    match kind {
        ArtifactKind::File => Ok(json::sha256_hex(raw)),
        _ => json::digest_text(raw, Limits::RECORD),
    }
}

/// Overall or per-item verification status.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Status {
    /// Bytes and joins agree.
    Verified,
    /// Something needed is absent; the finding names what was expected.
    MissingEvidence,
    /// Something present cannot be read or is not a valid record.
    InvalidEvidence,
    /// Present evidence contradicts itself.
    IntegrityConflict,
}

impl Status {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Status::Verified => "verified",
            Status::MissingEvidence => "missing_evidence",
            Status::InvalidEvidence => "invalid_evidence",
            Status::IntegrityConflict => "integrity_conflict",
        }
    }
}

/// One verifier finding.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Finding {
    /// Outcome class (never `verified`).
    pub status: Status,
    /// Stable finding code, e.g. `artifact_missing`, `digest_mismatch`, `dependency_mismatch`.
    pub code: &'static str,
    /// The artifact the finding is about.
    pub artifact: String,
    /// Human-readable explanation.
    pub message: String,
    /// The expected identity (fields depend on the code).
    pub expected: Value,
    /// What was found instead (`null` when nothing was found).
    pub actual: Value,
}

impl Finding {
    fn to_value(&self) -> Value {
        json::obj([
            ("status", self.status.as_str().into()),
            ("code", self.code.into()),
            ("artifact", self.artifact.as_str().into()),
            ("message", self.message.as_str().into()),
            ("expected", self.expected.clone()),
            ("actual", self.actual.clone()),
        ])
    }
}

/// Per-artifact result.
#[derive(Debug, Clone)]
struct Checked {
    artifact: Artifact,
    status: Status,
    present: bool,
    /// Digest of the bytes found (`None` when absent or unreadable).
    actual_sha256: Option<String>,
    /// Parsed record when the artifact is a readable JSON kind.
    value: Option<Value>,
    /// True when the record is a valid v1 record of its kind.
    valid: bool,
}

fn o<const N: usize>(pairs: [(&str, Value); N]) -> Value {
    json::obj(pairs)
}

fn opt(s: Option<&str>) -> Value {
    s.map_or(Value::Null, Value::from)
}

/// The verification report.
#[derive(Debug, Clone)]
pub struct Report {
    /// Worst status over artifacts and joins.
    pub status: Status,
    /// Manifest identifier.
    pub manifest_id: String,
    /// Per-artifact results (JSON objects, manifest order).
    pub artifacts: Vec<Value>,
    /// Resolved joins of decision events (JSON objects).
    pub joins: Vec<Value>,
    /// Every finding, in discovery order.
    pub findings: Vec<Finding>,
}

impl Report {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        o([
            ("status", self.status.as_str().into()),
            ("manifest_id", self.manifest_id.as_str().into()),
            ("artifacts", Value::Array(self.artifacts.clone())),
            ("joins", Value::Array(self.joins.clone())),
            (
                "findings",
                Value::Array(self.findings.iter().map(Finding::to_value).collect()),
            ),
        ])
    }
}

/// Verify a manifest file and the artifacts it names, relative to the manifest's directory. When
/// `path` is a directory, `manifest.json` inside it is used. An unreadable or invalid manifest is
/// an error (nothing can be verified); everything else is a finding in the report.
pub fn verify_path(path: &Path) -> Result<Report> {
    let file = if path.is_dir() {
        path.join("manifest.json")
    } else {
        path.to_path_buf()
    };
    let raw = std::fs::read(&file).map_err(|e| {
        Error::at(
            Code::InvalidRequest,
            "$",
            format!("cannot read manifest {}: {e}", file.display()),
        )
    })?;
    let m = manifest(&raw)?;
    let parent = match file.parent() {
        Some(p) if !p.as_os_str().is_empty() => p,
        _ => Path::new("."),
    };
    let root = parent.canonicalize().map_err(|e| {
        Error::at(
            Code::InvalidRequest,
            "$",
            format!(
                "cannot resolve the evidence directory {}: {e}",
                parent.display()
            ),
        )
    })?;
    Ok(verify_obtained(&m, &mut |a| obtain_inside(&root, a)))
}

/// Bytes read at a time when hashing a `file` artifact from disk.
pub const FILE_CHUNK_BYTES: usize = 64 * 1024;

/// SHA-256 (lowercase hex) of everything `reader` yields, read [`FILE_CHUNK_BYTES`] at a time, so
/// hashing a file costs one chunk of memory whatever its size. Equal to
/// [`artifact_digest`]`(ArtifactKind::File, bytes)` of the same bytes.
pub fn file_digest(reader: &mut dyn std::io::Read) -> std::io::Result<String> {
    use sha2::Digest as _;
    let mut hasher = sha2::Sha256::new();
    let mut buf = vec![0u8; FILE_CHUNK_BYTES];
    loop {
        match reader.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => hasher.update(&buf[..n]),
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(json::hex(&hasher.finalize()))
}

/// What the verifier obtained for one artifact.
enum Obtained {
    /// The whole content.
    Bytes(Vec<u8>),
    /// A `file` artifact hashed while it was read ([`file_digest`]); its bytes are not kept.
    FileDigest(String),
    /// A JSON artifact larger than the record bound, refused from its size without reading it.
    TooLarge(u64),
}

impl Obtained {
    /// The identity digest of what was obtained (the strict reader runs first for a JSON kind),
    /// and the bytes when they were kept (empty for a hashed `file` or a refused artifact).
    fn into_digest(self, kind: ArtifactKind) -> (Result<String>, Vec<u8>) {
        match self {
            Obtained::Bytes(raw) => (artifact_digest(kind, &raw), raw),
            Obtained::FileDigest(d) => (Ok(d), Vec::new()),
            Obtained::TooLarge(len) => (Err(json::too_large(len, Limits::RECORD)), Vec::new()),
        }
    }
}

/// A source of one artifact: `Ok(None)` when absent, `Err` when unreadable.
type Obtain<'a> = dyn FnMut(&Artifact) -> std::result::Result<Option<Obtained>, String> + 'a;

/// The identity digest of each `(kind, relative path)` under the directory `root`, read exactly as
/// [`verify_path`] reads a manifest's artifacts: every symbolic link is resolved and the result
/// must be a regular file inside `root` (a link that leads outside is refused and never opened, and
/// so is a named pipe or a device); a `file` is hashed [`FILE_CHUNK_BYTES`] at a time; a JSON kind
/// is read by the strict reader, and one over the record bound is refused from its size.
///
/// This is what the Python `build_manifest` digests with, so a manifest it builds names the same
/// bytes the verifier will read. An absent or refused file is `invalid_request`; a JSON artifact the
/// strict reader refuses keeps that reader's code (`duplicate_key`, `input_too_large`, ...).
pub fn digests_under(root: &Path, entries: &[(ArtifactKind, &str)]) -> Result<Vec<String>> {
    let root = root.canonicalize().map_err(|e| {
        Error::at(
            Code::InvalidRequest,
            "$",
            format!("cannot resolve the root directory {}: {e}", root.display()),
        )
    })?;
    entries
        .iter()
        .enumerate()
        .map(|(i, &(kind, rel))| {
            if !is_safe_path(rel) {
                return Err(Error::at(
                    Code::UnsafePath,
                    format!("$.artifacts[{i}].path"),
                    format!("artifact path {rel:?} must be relative and stay inside the root"),
                ));
            }
            let a = Artifact {
                name: String::new(),
                kind,
                path: rel.to_owned(),
                sha256: String::new(),
                required: true,
                depends_on: Vec::new(),
            };
            let unreadable = |why: &str| {
                Error::at(
                    Code::InvalidRequest,
                    "$",
                    format!("cannot read {rel:?}: {why}"),
                )
            };
            match obtain_inside(&root, &a) {
                Ok(Some(obtained)) => obtained.into_digest(kind).0,
                Ok(None) => Err(unreadable("no such file")),
                Err(e) => Err(unreadable(&e)),
            }
        })
        .collect()
}

/// [`resolve_inside`]'s checks, then: a `file` artifact is hashed in chunks; a JSON artifact over the
/// record bound is refused without being read (the strict reader would refuse it with the same
/// error); any other JSON artifact is read whole, as the strict reader needs.
fn obtain_inside(root: &Path, a: &Artifact) -> std::result::Result<Option<Obtained>, String> {
    let Some((real, len)) = resolve_inside(root, &a.path)? else {
        return Ok(None);
    };
    if a.kind == ArtifactKind::File {
        let mut f = std::fs::File::open(&real).map_err(|e| e.to_string())?;
        return file_digest(&mut f)
            .map(|d| Some(Obtained::FileDigest(d)))
            .map_err(|e| e.to_string());
    }
    if len > Limits::RECORD.max_bytes as u64 {
        return Ok(Some(Obtained::TooLarge(len)));
    }
    std::fs::read(&real)
        .map(|b| Some(Obtained::Bytes(b)))
        .map_err(|e| e.to_string())
}

/// Resolve the artifact at `rel` under the canonical directory `root` to its real path and size,
/// refusing anything that is not a regular file inside `root` once every symbolic link is resolved. A link that leads outside
/// the directory is never followed to its target's bytes, and a FIFO or device is never opened.
fn resolve_inside(
    root: &Path,
    rel: &str,
) -> std::result::Result<Option<(std::path::PathBuf, u64)>, String> {
    let real = match root.join(rel).canonicalize() {
        Ok(p) => p,
        // an absent file or a dangling link: the artifact is missing
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e.to_string()),
    };
    if !real.starts_with(root) {
        return Err("the path resolves outside the evidence directory".to_owned());
    }
    match std::fs::metadata(&real) {
        Ok(md) if md.is_file() => Ok(Some((real, md.len()))),
        Ok(_) => Err("not a regular file".to_owned()),
        Err(e) => Err(e.to_string()),
    }
}

/// A reader of artifact bytes by relative path: `Ok(None)` when absent, `Err` when unreadable.
pub type ReadArtifact<'a> = dyn FnMut(&str) -> std::result::Result<Option<Vec<u8>>, String> + 'a;

/// Verify a validated manifest, reading artifacts through `read`.
pub fn verify(m: &Manifest, read: &mut ReadArtifact<'_>) -> Report {
    verify_obtained(m, &mut |a| read(&a.path).map(|b| b.map(Obtained::Bytes)))
}

fn verify_obtained(m: &Manifest, obtain: &mut Obtain<'_>) -> Report {
    let mut findings = Vec::new();
    let mut checked: Vec<Checked> = m
        .artifacts
        .iter()
        .map(|a| check_artifact(a, obtain, &mut findings))
        .collect();
    let by_name: BTreeMap<String, usize> = checked
        .iter()
        .enumerate()
        .map(|(i, c)| (c.artifact.name.clone(), i))
        .collect();
    dependencies(&mut checked, &by_name, &mut findings);
    receipts_join(&mut checked, &mut findings);
    let joins = decisions_join(&mut checked, &mut findings);
    let status = findings
        .iter()
        .map(|f| f.status)
        .max()
        .unwrap_or(Status::Verified);
    let artifacts = checked
        .iter()
        .map(|c| {
            o([
                ("name", c.artifact.name.as_str().into()),
                ("kind", c.artifact.kind.as_str().into()),
                ("path", c.artifact.path.as_str().into()),
                ("required", Value::Bool(c.artifact.required)),
                ("expected_sha256", c.artifact.sha256.as_str().into()),
                ("actual_sha256", opt(c.actual_sha256.as_deref())),
                ("present", Value::Bool(c.present)),
                ("status", c.status.as_str().into()),
            ])
        })
        .collect();
    Report {
        status,
        manifest_id: m.manifest_id.clone(),
        artifacts,
        joins,
        findings,
    }
}

fn identity(a: &Artifact) -> Value {
    o([
        ("name", a.name.as_str().into()),
        ("kind", a.kind.as_str().into()),
        ("path", a.path.as_str().into()),
        ("sha256", a.sha256.as_str().into()),
    ])
}

fn check_artifact(a: &Artifact, obtain: &mut Obtain<'_>, out: &mut Vec<Finding>) -> Checked {
    let mut c = Checked {
        artifact: a.clone(),
        status: Status::Verified,
        present: false,
        actual_sha256: None,
        value: None,
        valid: false,
    };
    let obtained = match obtain(a) {
        Ok(Some(f)) => f,
        Ok(None) => {
            if a.required {
                c.status = Status::MissingEvidence;
                out.push(Finding {
                    status: Status::MissingEvidence,
                    code: "artifact_missing",
                    artifact: a.name.clone(),
                    message: format!(
                        "required {} {:?} is absent at {:?}",
                        a.kind.as_str(),
                        a.name,
                        a.path
                    ),
                    expected: identity(a),
                    actual: Value::Null,
                });
            }
            return c;
        }
        Err(e) => {
            c.present = true;
            c.status = Status::InvalidEvidence;
            out.push(Finding {
                status: Status::InvalidEvidence,
                code: "artifact_unreadable",
                artifact: a.name.clone(),
                message: format!("cannot read {:?}: {e}", a.path),
                expected: identity(a),
                actual: Value::Null,
            });
            return c;
        }
    };
    c.present = true;
    // Strict read first: a duplicate key (or any profile violation) stops here, before a digest.
    let (digest, raw) = obtained.into_digest(a.kind);
    let digest = match digest {
        Ok(d) => d,
        Err(e) => {
            c.status = Status::InvalidEvidence;
            out.push(Finding {
                status: Status::InvalidEvidence,
                code: "artifact_unreadable",
                artifact: a.name.clone(),
                message: format!(
                    "{:?} was rejected by the strict reader before any digest: {e}",
                    a.path
                ),
                expected: identity(a),
                actual: o([("code", e.code.as_str().into()), ("sha256", Value::Null)]),
            });
            return c;
        }
    };
    if digest != a.sha256 {
        c.status = Status::IntegrityConflict;
        out.push(Finding {
            status: Status::IntegrityConflict,
            code: "digest_mismatch",
            artifact: a.name.clone(),
            message: format!(
                "{:?} has digest {digest}, the manifest declares {}",
                a.path, a.sha256
            ),
            expected: identity(a),
            actual: o([("sha256", digest.as_str().into())]),
        });
    }
    c.actual_sha256 = Some(digest);
    if let Some(kind) = a.kind.wire_kind() {
        // The digest succeeded, so the bytes are UTF-8 and parse under the same profile.
        let v = std::str::from_utf8(&raw)
            .ok()
            .and_then(|t| json::parse_with(t, Limits::RECORD).ok());
        if let Some(v) = v {
            let issues = wire::validate(&v, kind);
            if issues.is_empty() {
                c.valid = true;
            } else {
                c.status = c.status.max(Status::InvalidEvidence);
                out.push(Finding {
                    status: Status::InvalidEvidence,
                    code: "artifact_invalid",
                    artifact: a.name.clone(),
                    message: format!(
                        "{:?} is not a valid {}: {}",
                        a.path,
                        kind.schema(),
                        issues[0].message
                    ),
                    expected: identity(a),
                    actual: o([
                        ("code", issues[0].code.as_str().into()),
                        ("path", issues[0].path.as_str().into()),
                    ]),
                });
            }
            c.value = Some(v);
        }
    }
    c
}

/// INT-RELEASE-AC04: every declared dependency digest must equal the digest of the artifact found.
fn dependencies(
    checked: &mut [Checked],
    by_name: &BTreeMap<String, usize>,
    out: &mut Vec<Finding>,
) {
    for i in 0..checked.len() {
        let deps = checked[i].artifact.depends_on.clone();
        for d in deps {
            let Some(&j) = by_name.get(&d.name) else {
                continue; // rejected when the manifest was read
            };
            let (dep_present, dep_sha) = (checked[j].present, checked[j].actual_sha256.clone());
            let name = checked[i].artifact.name.clone();
            match dep_sha.as_deref() {
                None if !dep_present => {
                    checked[i].status = checked[i].status.max(Status::MissingEvidence);
                    out.push(Finding {
                        status: Status::MissingEvidence,
                        code: "dependency_missing",
                        artifact: name.clone(),
                        message: format!("{name:?} depends on {:?}, which is absent", d.name),
                        expected: o([
                            ("dependency", d.name.as_str().into()),
                            ("sha256", d.sha256.as_str().into()),
                        ]),
                        actual: Value::Null,
                    });
                }
                None => {} // unreadable: already reported on the dependency itself
                Some(actual) if actual != d.sha256 => {
                    checked[i].status = Status::IntegrityConflict;
                    out.push(Finding {
                        status: Status::IntegrityConflict,
                        code: "dependency_mismatch",
                        artifact: name.clone(),
                        message: format!(
                            "{name:?} was built against {:?} with digest {}, but that artifact has digest {actual}",
                            d.name, d.sha256
                        ),
                        expected: o([("dependency", d.name.as_str().into()), ("sha256", d.sha256.as_str().into())]),
                        actual: o([("dependency", d.name.as_str().into()), ("sha256", actual.into())]),
                    });
                }
                Some(_) => {}
            }
        }
    }
}

/// Bundles present in the manifest by the digest of their actual bytes.
fn bundles(checked: &[Checked]) -> Vec<(usize, &str, wire::Contract)> {
    checked
        .iter()
        .enumerate()
        .filter(|(_, c)| c.artifact.kind == ArtifactKind::ContractBundle && c.valid)
        .filter_map(|(i, c)| {
            let d = c.actual_sha256.as_deref()?;
            let k = wire::contract(c.value.as_ref()?, "$").ok()?;
            Some((i, d, k))
        })
        .collect()
}

/// The `subject` and `release_id` of a receipt or decision must equal those of the bundle its
/// digest resolves to, as `assess_coverage` requires. Each field that differs is one
/// `identity_mismatch` integrity conflict, in coverage's order (subject, then release_id).
/// Returns true when any field differs.
fn identity_findings(
    artifact: &str,
    what: &str,
    (subject, release_id): (&str, &str),
    bundle_name: &str,
    bundle_sha256: &str,
    bundle: &wire::Contract,
    out: &mut Vec<Finding>,
) -> bool {
    let mut differs = false;
    for (field, expected, found) in [
        ("subject", bundle.subject.as_str(), subject),
        ("release_id", bundle.release_id.as_str(), release_id),
    ] {
        if expected == found {
            continue;
        }
        differs = true;
        out.push(Finding {
            status: Status::IntegrityConflict,
            code: "identity_mismatch",
            artifact: artifact.to_owned(),
            message: format!(
                "{what} has {field} {found:?}, but bundle {bundle_sha256} it names has {field} {expected:?}"
            ),
            expected: o([
                ("kind", "contract_bundle".into()),
                ("name", bundle_name.into()),
                ("sha256", bundle_sha256.into()),
                ("field", field.into()),
                ("value", expected.into()),
            ]),
            actual: o([("field", field.into()), ("value", found.into())]),
        });
    }
    differs
}

/// Each receipt's `bundle_sha256` must resolve to a bundle present in the manifest, and the
/// receipt's subject and release must be that bundle's (`identity_mismatch` otherwise). A bundle
/// of the same subject and release with a different digest is an integrity conflict
/// (DHR-PROVENANCE-AC02: a rule changed while the receipt kept the old digest); no bundle of that
/// release at all is missing evidence.
fn receipts_join(checked: &mut [Checked], out: &mut Vec<Finding>) {
    let found: Vec<(usize, String, wire::Contract)> = bundles(checked)
        .into_iter()
        .map(|(i, d, k)| (i, d.to_owned(), k))
        .collect();
    let names: Vec<String> = checked.iter().map(|c| c.artifact.name.clone()).collect();
    for c in checked.iter_mut() {
        if c.artifact.kind != ArtifactKind::CapabilityReceipt || !c.valid {
            continue;
        }
        let Some(r) = c.value.as_ref().and_then(|v| wire::receipt(v, "$").ok()) else {
            continue;
        };
        if let Some((i, d, k)) = found.iter().find(|(_, d, _)| *d == r.bundle_sha256) {
            let what = format!("receipt for deployment {:?}", r.deployment_id);
            let ids = (r.subject.as_str(), r.release_id.as_str());
            if identity_findings(&c.artifact.name, &what, ids, &names[*i], d, k, out) {
                c.status = Status::IntegrityConflict;
            }
            continue;
        }
        let same_release: Vec<&(usize, String, wire::Contract)> = found
            .iter()
            .filter(|(_, _, k)| k.subject == r.subject && k.release_id == r.release_id)
            .collect();
        let expected = o([
            ("kind", "contract_bundle".into()),
            ("subject", r.subject.as_str().into()),
            ("release_id", r.release_id.as_str().into()),
            ("sha256", r.bundle_sha256.as_str().into()),
        ]);
        if let Some((_, d, _)) = same_release.first() {
            c.status = Status::IntegrityConflict;
            out.push(Finding {
                status: Status::IntegrityConflict,
                code: "receipt_bundle_mismatch",
                artifact: c.artifact.name.clone(),
                message: format!(
                    "receipt for deployment {:?} names bundle {}, but the {} bundle present has digest {d}",
                    r.deployment_id, r.bundle_sha256, r.release_id
                ),
                expected,
                actual: o([("sha256", d.as_str().into())]),
            });
        } else {
            c.status = c.status.max(Status::MissingEvidence);
            out.push(Finding {
                status: Status::MissingEvidence,
                code: "bundle_missing",
                artifact: c.artifact.name.clone(),
                message: format!(
                    "receipt for deployment {:?} names bundle {}, which is not in the evidence",
                    r.deployment_id, r.bundle_sha256
                ),
                expected,
                actual: Value::Null,
            });
        }
    }
}

/// DHR-PROVENANCE-AC01: each decision joins to the receipt of its own deployment instance that
/// names the same bundle digest, then to that bundle, and must replay under that bundle's rule.
fn decisions_join(checked: &mut [Checked], out: &mut Vec<Finding>) -> Vec<Value> {
    let found: Vec<(usize, String, wire::Contract)> = bundles(checked)
        .into_iter()
        .map(|(i, d, k)| (i, d.to_owned(), k))
        .collect();
    let names: Vec<String> = checked.iter().map(|c| c.artifact.name.clone()).collect();
    let receipts: Vec<(String, wire::Receipt)> = checked
        .iter()
        .filter(|c| c.artifact.kind == ArtifactKind::CapabilityReceipt && c.valid)
        .filter_map(|c| {
            let r = wire::receipt(c.value.as_ref()?, "$").ok()?;
            Some((c.artifact.name.clone(), r))
        })
        .collect();
    let mut joins = Vec::new();
    for c in checked.iter_mut() {
        if c.artifact.kind != ArtifactKind::DecisionEvent || !c.valid {
            continue;
        }
        let Some(d) = c.value.as_ref().and_then(|v| wire::decision(v, "$").ok()) else {
            continue;
        };
        let mut push = |c: &mut Checked,
                        status: Status,
                        code: &'static str,
                        message: String,
                        expected: Value,
                        actual: Value| {
            c.status = c.status.max(status);
            out.push(Finding {
                status,
                code,
                artifact: c.artifact.name.clone(),
                message,
                expected,
                actual,
            });
        };
        let receipt = receipts.iter().find(|(_, r)| {
            r.deployment_id == d.deployment_id && r.bundle_sha256 == d.bundle_sha256
        });
        let Some((receipt_name, _)) = receipt else {
            push(
                c,
                Status::MissingEvidence,
                "receipt_missing",
                format!(
                    "no receipt of deployment {:?} names bundle {}",
                    d.deployment_id, d.bundle_sha256
                ),
                o([
                    ("kind", "capability_receipt".into()),
                    ("deployment_id", d.deployment_id.as_str().into()),
                    ("bundle_sha256", d.bundle_sha256.as_str().into()),
                ]),
                Value::Null,
            );
            joins.push(join_value(
                &c.artifact.name,
                &d,
                None,
                None,
                None,
                "missing_evidence",
            ));
            continue;
        };
        let Some((bundle_index, _, bundle)) =
            found.iter().find(|(_, dg, _)| *dg == d.bundle_sha256)
        else {
            // The receipt join already reported the bundle as missing or conflicting.
            push(
                c,
                Status::MissingEvidence,
                "bundle_missing",
                format!(
                    "bundle {} of the decision's deployment is not in the evidence",
                    d.bundle_sha256
                ),
                o([
                    ("kind", "contract_bundle".into()),
                    ("release_id", d.release_id.as_str().into()),
                    ("sha256", d.bundle_sha256.as_str().into()),
                ]),
                Value::Null,
            );
            joins.push(join_value(
                &c.artifact.name,
                &d,
                Some(receipt_name),
                None,
                None,
                "missing_evidence",
            ));
            continue;
        };
        let what = format!("decision {:?}", d.event_id);
        let ids = (d.subject.as_str(), d.release_id.as_str());
        let name = c.artifact.name.clone();
        let names_bundle = &names[*bundle_index];
        let mut differ = Vec::new();
        let identity_differs = identity_findings(
            &name,
            &what,
            ids,
            names_bundle,
            &d.bundle_sha256,
            bundle,
            &mut differ,
        );
        for f in differ {
            push(c, f.status, f.code, f.message, f.expected, f.actual);
        }
        let Some(rule) = bundle.rules.iter().find(|r| r.rule_id == d.rule_id) else {
            push(
                c,
                Status::IntegrityConflict,
                "decision_rule_mismatch",
                format!("bundle {} has no rule {:?}", d.bundle_sha256, d.rule_id),
                o([("rule_id", d.rule_id.as_str().into())]),
                Value::Null,
            );
            joins.push(join_value(
                &c.artifact.name,
                &d,
                Some(receipt_name),
                Some(&d.bundle_sha256),
                None,
                "integrity_conflict",
            ));
            continue;
        };
        let same_rule = rule.operation == d.operation
            && rule.scope == d.scope
            && rule.unit == d.unit
            && rule.enforcement_point == d.enforcement_point
            && rule.limit_inclusive == d.limit_inclusive;
        let replayed =
            admission::action_for(d.current, d.requested_increment, rule.limit_inclusive);
        let status = if !same_rule {
            push(
                c,
                Status::IntegrityConflict,
                "decision_rule_mismatch",
                format!(
                    "decision {:?} carries limit {} / {} {} {} {}, the bound rule has limit {} / {} {} {} {}",
                    d.event_id, d.limit_inclusive, d.operation, d.scope, d.unit, d.enforcement_point,
                    rule.limit_inclusive, rule.operation, rule.scope, rule.unit, rule.enforcement_point
                ),
                o([("limit_inclusive", rule.limit_inclusive.into()), ("unit", rule.unit.as_str().into())]),
                o([("limit_inclusive", d.limit_inclusive.into()), ("unit", d.unit.as_str().into())]),
            );
            "integrity_conflict"
        } else if replayed.as_str() != d.action {
            push(
                c,
                Status::IntegrityConflict,
                "decision_replay_mismatch",
                format!(
                    "decision {:?} records {}, the bound rule gives {}",
                    d.event_id,
                    d.action,
                    replayed.as_str()
                ),
                o([("action", replayed.as_str().into())]),
                o([("action", d.action.as_str().into())]),
            );
            "integrity_conflict"
        } else if identity_differs {
            "integrity_conflict"
        } else {
            "verified"
        };
        joins.push(join_value(
            &c.artifact.name,
            &d,
            Some(receipt_name),
            Some(&d.bundle_sha256),
            Some((rule.limit_inclusive, replayed.as_str())),
            status,
        ));
    }
    joins
}

fn join_value(
    name: &str,
    d: &wire::Decision,
    receipt: Option<&String>,
    bundle: Option<&String>,
    replay: Option<(u64, &str)>,
    status: &str,
) -> Value {
    o([
        ("decision", name.into()),
        ("deployment_id", d.deployment_id.as_str().into()),
        ("bundle_sha256", d.bundle_sha256.as_str().into()),
        ("receipt", opt(receipt.map(String::as_str))),
        ("bundle", opt(bundle.map(String::as_str))),
        ("rule_id", d.rule_id.as_str().into()),
        (
            "limit_inclusive",
            replay.map_or(Value::Null, |r| r.0.into()),
        ),
        ("replayed_action", opt(replay.map(|r| r.1))),
        ("recorded_action", d.action.as_str().into()),
        ("status", status.into()),
    ])
}

// ---------------------------------------------------------------------------------------------
// INT-RELEASE-AC03: semantic release diff
// ---------------------------------------------------------------------------------------------

/// Rule fields whose change alters what a rule means: a release that changes one needs an
/// explicit `dhrithi.migration/1` record even when every JSON field name is unchanged.
pub const SEMANTIC_FIELDS: [&str; 5] = [
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "required_mode",
];
/// Rule fields whose change is a revision of the same rule (reported, no migration needed).
pub const REVISION_FIELDS: [&str; 2] = ["limit_inclusive", "source_id"];

const MIGRATION_FIELDS: &[&str] = &[
    "schema",
    "from_bundle_sha256",
    "to_bundle_sha256",
    "changes",
    "reason",
];
/// Rules of a bundle by `rule_id`, each as its raw field map.
type Rules = BTreeMap<String, BTreeMap<String, Value>>;

const CHANGE_FIELDS: &[&str] = &["rule_id", "field", "from", "to"];

fn rule_map(bundle: &Value, side: &str) -> Result<(String, Rules)> {
    let digest = json::content_digest(bundle)?;
    let rules = bundle
        .get("rules")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            Error::at(
                Code::MissingField,
                format!("{side}.rules"),
                "a bundle needs a rules array",
            )
        })?;
    let mut out = BTreeMap::new();
    for (i, r) in rules.iter().enumerate() {
        let m = r.as_object().ok_or_else(|| {
            Error::at(
                Code::NotAnObject,
                format!("{side}.rules[{i}]"),
                "a rule must be an object",
            )
        })?;
        let id = m.get("rule_id").and_then(Value::as_str).ok_or_else(|| {
            Error::at(
                Code::MissingField,
                format!("{side}.rules[{i}].rule_id"),
                "a rule needs a rule_id",
            )
        })?;
        if out.insert(id.to_owned(), m.clone()).is_some() {
            return Err(Error::at(
                Code::DuplicateRuleId,
                format!("{side}.rules[{i}].rule_id"),
                format!("rule {id:?} appears twice"),
            ));
        }
    }
    Ok((digest, out))
}

/// Compare two bundles rule by rule. Both are read structurally (so a value v1 cannot express,
/// such as a `worker` scope, is still compared and reported); each side's v1 validity is reported
/// separately. Status: `unchanged`, `revised` (only revision fields or added rules changed),
/// `migration_required` (a semantic field changed, a rule was removed, or a rule's field names
/// differ) or `migrated` (every such change is covered by `migration`).
pub fn semantic_diff(old: &[u8], new: &[u8], migration: Option<&[u8]>) -> Result<Value> {
    let read = |b: &[u8], side: &str| -> Result<Value> {
        let t = std::str::from_utf8(b)
            .map_err(|e| Error::at(Code::InvalidJson, side, format!("not UTF-8: {e}")))?;
        json::parse_with(t, Limits::RECORD)
    };
    let (ov, nv) = (read(old, "old")?, read(new, "new")?);
    let (od, orules) = rule_map(&ov, "old")?;
    let (nd, nrules) = rule_map(&nv, "new")?;
    let mut changes: Vec<(String, String, Value, Value, &'static str)> = Vec::new();
    for (id, o_rule) in &orules {
        let Some(n_rule) = nrules.get(id) else {
            changes.push((
                id.clone(),
                "rule".into(),
                "present".into(),
                Value::Null,
                "semantic",
            ));
            continue;
        };
        let keys: BTreeSet<&String> = o_rule.keys().chain(n_rule.keys()).collect();
        for k in keys {
            let (a, b) = (o_rule.get(k), n_rule.get(k));
            if a == b {
                continue;
            }
            let class = if SEMANTIC_FIELDS.contains(&k.as_str()) || a.is_none() || b.is_none() {
                "semantic"
            } else {
                "revision"
            };
            changes.push((
                id.clone(),
                k.clone(),
                a.cloned().unwrap_or(Value::Null),
                b.cloned().unwrap_or(Value::Null),
                class,
            ));
        }
    }
    for id in nrules.keys().filter(|id| !orules.contains_key(*id)) {
        changes.push((
            id.clone(),
            "rule".into(),
            Value::Null,
            "present".into(),
            "revision",
        ));
    }
    for k in ["subject", "release_id"] {
        if ov.get(k) != nv.get(k) {
            changes.push((
                String::new(),
                k.into(),
                ov.get(k).cloned().unwrap_or(Value::Null),
                nv.get(k).cloned().unwrap_or(Value::Null),
                "revision",
            ));
        }
    }
    let semantic: Vec<&(String, String, Value, Value, &str)> =
        changes.iter().filter(|c| c.4 == "semantic").collect();
    let mut uncovered: Vec<Value> = Vec::new();
    let mut migration_issues: Vec<Value> = Vec::new();
    if let Some(raw) = migration {
        let mv = read(raw, "migration")?;
        let covered = migration_changes(&mv, &od, &nd, &mut migration_issues)?;
        for c in &semantic {
            if !covered.contains(&(c.0.clone(), c.1.clone(), c.2.clone(), c.3.clone())) {
                uncovered.push(change_value(c));
            }
        }
    } else {
        uncovered = semantic.iter().map(|c| change_value(c)).collect();
    }
    let status = if changes.is_empty() {
        "unchanged"
    } else if semantic.is_empty() {
        "revised"
    } else if uncovered.is_empty() && migration_issues.is_empty() {
        "migrated"
    } else {
        "migration_required"
    };
    let v1 = |v: &Value| -> Value {
        Value::Array(
            wire::validate(v, Kind::Contract)
                .iter()
                .map(|i| {
                    o([
                        ("code", i.code.as_str().into()),
                        ("path", i.path.as_str().into()),
                        ("message", i.message.as_str().into()),
                    ])
                })
                .collect(),
        )
    };
    Ok(o([
        ("status", status.into()),
        ("old_sha256", od.as_str().into()),
        ("new_sha256", nd.as_str().into()),
        (
            "changes",
            Value::Array(changes.iter().map(change_value).collect()),
        ),
        ("uncovered", Value::Array(uncovered)),
        ("migration_issues", Value::Array(migration_issues)),
        ("old_v1_issues", v1(&ov)),
        ("new_v1_issues", v1(&nv)),
    ]))
}

fn change_value(c: &(String, String, Value, Value, &'static str)) -> Value {
    o([
        (
            "rule_id",
            if c.0.is_empty() {
                Value::Null
            } else {
                c.0.as_str().into()
            },
        ),
        ("field", c.1.as_str().into()),
        ("from", c.2.clone()),
        ("to", c.3.clone()),
        ("class", c.4.into()),
    ])
}

type Change = (String, String, Value, Value);

fn migration_changes(
    v: &Value,
    od: &str,
    nd: &str,
    problems: &mut Vec<Value>,
) -> Result<Vec<Change>> {
    if let Some(issue) = wire::check_major(v, MIGRATION_SCHEMA, "$") {
        return Err(Error::from_issues(
            "unsupported migration schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, "$", MIGRATION_FIELDS, &mut is)?;
        let from = f.digest("from_bundle_sha256", &mut is);
        let to = f.digest("to_bundle_sha256", &mut is);
        if let Some(r) = v.get("reason") {
            if r.as_str().is_none() {
                is.push(Issue::new(
                    Code::InvalidType,
                    "$.reason",
                    "reason must be a string",
                ));
            }
        }
        let items = f.array("changes", &mut is)?;
        let mut out = Vec::new();
        for (i, c) in items.iter().enumerate() {
            let p = f.item_path("changes", i);
            let cf = Fields::open(c, &p, CHANGE_FIELDS, &mut is)?;
            let rule = cf.ident("rule_id", &mut is)?;
            let field = cf.string("field", &mut is)?;
            let a = cf.required("from", &mut is)?;
            let b = cf.required("to", &mut is)?;
            out.push((rule.to_owned(), field.to_owned(), a.clone(), b.clone()));
        }
        Some((from?.to_owned(), to?.to_owned(), out))
    })();
    let Some((from, to, changes)) = out.filter(|_| is.is_empty()) else {
        return Err(Error::from_issues(
            format!("not a valid {MIGRATION_SCHEMA} record"),
            is,
        ));
    };
    if from != od || to != nd {
        problems.push(o([
            ("code", "migration_digest_mismatch".into()),
            (
                "message",
                format!("the migration covers {from} -> {to}, not {od} -> {nd}").into(),
            ),
        ]));
    }
    Ok(changes)
}
