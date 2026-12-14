//! Bytes-in and batch entry points, the batch import, the budget
//! ledger and the provenance verifier. Lean returns: hot paths hand back small tuples of
//! strings, booleans and integers; a JSON envelope is produced only for an error or a rich report.
//! Every call releases the GIL.

use crate::Store;
use dhrithi_core::api;
use dhrithi_core::batch;
use dhrithi_core::budget;
use dhrithi_core::error::Error;
use dhrithi_core::import;
use dhrithi_core::json::{self, Limits};
use dhrithi_core::provenance;
use dhrithi_core::store::sqlite::SqliteStore;
use dhrithi_core::store::{Durability, EvidenceStore, Imported};
use dhrithi_core::wire::Kind;
use pyo3::prelude::*;
use pyo3::pybacked::PyBackedBytes;
use pyo3::types::PyBytes;
use std::path::PathBuf;

fn err_env(e: Error) -> String {
    api::envelope(Err(e))
}

fn kind_of(kind: &str) -> Result<Option<Kind>, String> {
    if kind.is_empty() {
        return Ok(None);
    }
    Kind::from_name(kind).map(Some).ok_or_else(|| {
        err_env(Error::at(
            dhrithi_core::error::Code::InvalidRequest,
            "$.kind",
            format!("kind {kind:?} is not contract, receipt or decision"),
        ))
    })
}

/// Canonical digest of JSON text given as bytes: `(sha256, None)` or `(None, error envelope)`.
#[pyfunction]
fn digest_bytes(py: Python<'_>, data: &[u8]) -> (Option<String>, Option<String>) {
    match py.detach(|| batch::digest(data)) {
        Ok(d) => (Some(d), None),
        Err(e) => (None, Some(err_env(e))),
    }
}

/// Canonical bytes and digest: `(bytes, sha256, None)` or `(None, None, error envelope)`.
#[pyfunction]
fn canonical_bytes<'py>(
    py: Python<'py>,
    data: &[u8],
) -> (Option<Bound<'py, PyBytes>>, Option<String>, Option<String>) {
    match py.detach(|| batch::canonical(data).map(|c| (json::sha256_hex(&c), c))) {
        Ok((d, c)) => (Some(PyBytes::new(py, &c)), Some(d), None),
        Err(e) => (None, None, Some(err_env(e))),
    }
}

/// [`canonical_bytes`] for JSON text in a `str` (the Python layer's `json.dumps` output).
#[pyfunction]
fn canonical_text<'py>(
    py: Python<'py>,
    text: &str,
) -> (Option<Bound<'py, PyBytes>>, Option<String>, Option<String>) {
    canonical_bytes(py, text.as_bytes())
}

type CheckedTuple = (
    bool,
    Option<&'static str>,
    Option<String>,
    Option<String>,
    Option<String>,
);

fn checked_tuple(c: batch::Checked) -> CheckedTuple {
    let issues = if c.issues.is_empty() {
        None
    } else {
        Some(json::to_string(&batch::issues_value(&c.issues)))
    };
    let schema = c.schema.map(std::borrow::Cow::into_owned);
    (c.valid, c.kind.map(Kind::name), c.sha256, issues, schema)
}

/// Validate one record given as bytes: `((valid, kind, sha256, issues_json, schema), None)` or
/// `(None, error envelope)` for a bad `kind` argument. `digest` false skips the digest.
#[pyfunction]
#[pyo3(signature = (data, kind, digest=true))]
fn check_bytes(
    py: Python<'_>,
    data: &[u8],
    kind: &str,
    digest: bool,
) -> (Option<CheckedTuple>, Option<String>) {
    match kind_of(kind) {
        Err(e) => (None, Some(e)),
        Ok(k) => (
            Some(checked_tuple(
                py.detach(|| batch::check_with(data, k, digest)),
            )),
            None,
        ),
    }
}

/// Validate many records: a list of `(valid, kind, sha256, issues_json, schema)`, or an error
/// envelope.
#[pyfunction]
fn check_many(
    py: Python<'_>,
    items: Vec<PyBackedBytes>,
    kind: &str,
) -> (Option<Vec<CheckedTuple>>, Option<String>) {
    let k = match kind_of(kind) {
        Err(e) => return (None, Some(e)),
        Ok(k) => k,
    };
    let out = py.detach(|| {
        let slices: Vec<&[u8]> = items.iter().map(|b| b.as_ref()).collect();
        batch::check_many(&slices, k)
    });
    (Some(out.into_iter().map(checked_tuple).collect()), None)
}

/// Digest many documents: `(digests, errors)` where `digests[i]` is None when item `i` failed and
/// `errors` lists `(i, error envelope)`.
#[pyfunction]
fn digest_many(
    py: Python<'_>,
    items: Vec<PyBackedBytes>,
) -> (Vec<Option<String>>, Vec<(usize, String)>) {
    let out = py.detach(|| {
        let slices: Vec<&[u8]> = items.iter().map(|b| b.as_ref()).collect();
        batch::digest_many(&slices)
    });
    let mut digests = Vec::with_capacity(out.len());
    let mut errors = Vec::new();
    for (i, r) in out.into_iter().enumerate() {
        match r {
            Ok(d) => digests.push(Some(d)),
            Err(e) => {
                digests.push(None);
                errors.push((i, err_env(e)));
            }
        }
    }
    (digests, errors)
}

/// Coverage for many receipts against one bundle: `(results, None)` where each result is
/// `(status, report_json)` or `(None, error envelope)`; or `(None, error envelope)` when the bundle
/// itself cannot be read.
#[pyfunction]
#[allow(clippy::type_complexity)]
fn coverage_many(
    py: Python<'_>,
    bundle: &[u8],
    receipts: Vec<PyBackedBytes>,
    deployments: Vec<String>,
) -> (Option<Vec<(Option<String>, String)>>, Option<String>) {
    let r = py.detach(|| {
        let items: Vec<(&[u8], &str)> = receipts
            .iter()
            .zip(deployments.iter())
            .map(|(r, d)| (r.as_ref(), d.as_str()))
            .collect();
        batch::coverage_many(bundle, &items).map(|rs| {
            rs.into_iter()
                .map(|r| match r {
                    Ok(rep) => (
                        Some(rep.status.as_str().to_owned()),
                        json::to_string(&rep.to_value()),
                    ),
                    Err(e) => (None, err_env(e)),
                })
                .collect::<Vec<_>>()
        })
    });
    match r {
        Ok(v) => (Some(v), None),
        Err(e) => (None, Some(err_env(e))),
    }
}

/// The outcomes of a batch import, kept native; statuses are read in one call and an outcome's
/// full report is built only when asked for.
#[pyclass(frozen, module = "dhrithi._native")]
struct ImportBatch {
    items: Vec<Result<Imported, Error>>,
}

#[pymethods]
impl ImportBatch {
    fn __len__(&self) -> usize {
        self.items.len()
    }

    /// `accepted`, `duplicate`, `conflict` or `rejected`, in input order.
    fn statuses(&self) -> Vec<&'static str> {
        self.items
            .iter()
            .map(|r| match r {
                Ok(i) => i.status.as_str(),
                Err(_) => "rejected",
            })
            .collect()
    }

    /// The envelope of item `i`: the import outcome, or the rejection error.
    fn item(&self, i: usize) -> String {
        match self.items.get(i) {
            None => err_env(Error::at(
                dhrithi_core::error::Code::InvalidRequest,
                "$",
                format!("index {i} is out of range"),
            )),
            Some(Ok(imp)) => api::envelope(Ok(imp.to_value())),
            Some(Err(e)) => err_env(e.clone()),
        }
    }
}

/// Import many events in one store transaction: `(batch, None)` or `(None, error envelope)`.
#[pyfunction]
fn record_many(
    py: Python<'_>,
    store: &Bound<'_, Store>,
    events: Vec<PyBackedBytes>,
    bundle: &str,
) -> (Option<ImportBatch>, Option<String>) {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    let r = py.detach(|| {
        let b = if bundle.is_empty() {
            None
        } else {
            Some(json::parse_with(bundle, Limits::RECORD)?)
        };
        let slices: Vec<&[u8]> = events.iter().map(|b| b.as_ref()).collect();
        import::record_many(inner, &slices, b.as_ref())
    });
    match r {
        Ok(items) => (Some(ImportBatch { items }), None),
        Err(e) => (None, Some(err_env(e))),
    }
}

/// The receipt fields of one import, as a tuple:
/// `(status, sequence, tenant, deployment_scope, schema_major, producer, event_id, payload_sha256,
/// delivered_sha256, conflict JSON or None)`.
type OneImport = (
    &'static str,
    i64,
    String,
    String,
    i64,
    String,
    String,
    String,
    String,
    Option<String>,
);

/// Import one event (the `record_event` path) with a lean return: `(fields, None)` or
/// `(None, error envelope)`. Same validation, store step and errors as `Store.record`.
#[pyfunction]
fn record_one(
    py: Python<'_>,
    store: &Bound<'_, Store>,
    event: &str,
    bundle: &str,
) -> (Option<OneImport>, Option<String>) {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    let r = py.detach(|| {
        let b = if bundle.is_empty() {
            None
        } else {
            Some(json::parse_with(bundle, Limits::RECORD)?)
        };
        import::record_event(inner, event, b.as_ref())
    });
    match r {
        Ok(i) => {
            let conflict = i.conflict.as_ref().map(|c| json::to_string(&c.to_value()));
            let e = i.event;
            (
                Some((
                    i.status.as_str(),
                    e.sequence,
                    e.tenant,
                    e.deployment_scope,
                    e.key.schema_major,
                    e.key.producer,
                    e.key.event_id,
                    e.payload_sha256,
                    i.delivered_sha256,
                    conflict,
                )),
                None,
            )
        }
        Err(e) => (None, Some(err_env(e))),
    }
}

/// Open a SQLite store with an explicit durability (`full` or `normal`).
#[pyfunction]
#[pyo3(signature = (path, tenant, deployment_id=None, durability="full"))]
fn open_store(
    py: Python<'_>,
    path: PathBuf,
    tenant: &str,
    deployment_id: Option<&str>,
    durability: &str,
) -> (Option<Store>, Option<String>) {
    let r = py.detach(|| {
        let d = Durability::from_name(durability)?;
        let scope = api::scope(tenant, deployment_id)?;
        Ok::<Box<dyn EvidenceStore>, Error>(Box::new(SqliteStore::open_with(&path, scope, d)?))
    });
    match r {
        Ok(inner) => (Some(Store { inner }), None),
        Err(e) => (None, Some(err_env(e))),
    }
}

/// Reserve against the root-run budget ledger: the outcome envelope.
#[pyfunction]
fn budget_reserve(py: Python<'_>, store: &Bound<'_, Store>, request: &[u8]) -> String {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    py.detach(|| api::envelope(budget::reserve(inner, request).map(|o| o.to_value())))
}

/// Record a settlement observation: the outcome envelope.
#[pyfunction]
fn budget_observe(py: Python<'_>, store: &Bound<'_, Store>, command: &[u8]) -> String {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    py.detach(|| api::envelope(budget::observe(inner, command).map(|o| o.to_value())))
}

/// Grant the next fencing epoch of a lease: `{"epoch": n}` envelope.
#[pyfunction]
fn budget_grant_epoch(
    py: Python<'_>,
    store: &Bound<'_, Store>,
    run_id: &str,
    lease_id: &str,
) -> String {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    py.detach(|| {
        api::envelope(
            budget::grant_epoch(inner, run_id, lease_id).map(|e| json::obj([("epoch", e.into())])),
        )
    })
}

/// The ledger rows, reservations and audit log of a run: envelope.
#[pyfunction]
fn budget_state(py: Python<'_>, store: &Bound<'_, Store>, run_id: &str) -> String {
    let inner: &dyn EvidenceStore = store.get().inner.as_ref();
    py.detach(|| api::envelope(budget::state(inner, run_id)))
}

/// Verify an evidence manifest (file or directory holding `manifest.json`): report envelope.
#[pyfunction]
fn provenance_verify(py: Python<'_>, path: PathBuf) -> String {
    py.detach(|| api::envelope(provenance::verify_path(&path).map(|r| r.to_value())))
}

/// Read and validate a manifest from raw bytes: envelope with `{"manifest_id", "artifacts"}`.
#[pyfunction]
fn provenance_manifest(py: Python<'_>, data: &[u8]) -> String {
    py.detach(|| {
        api::envelope(provenance::manifest(data).map(|m| {
            json::obj([
                ("manifest_id", m.manifest_id.as_str().into()),
                ("artifacts", m.artifacts.len().into()),
            ])
        }))
    })
}

/// Identity digest of an artifact's bytes for its kind: `{"sha256": ...}` envelope.
#[pyfunction]
fn artifact_digest(py: Python<'_>, kind: &str, data: &[u8]) -> String {
    py.detach(|| {
        let r = provenance::ArtifactKind::from_name(kind)
            .ok_or_else(|| {
                Error::at(
                    dhrithi_core::error::Code::InvalidRequest,
                    "$.kind",
                    format!("unknown artifact kind {kind:?}"),
                )
            })
            .and_then(|k| provenance::artifact_digest(k, data))
            .map(|d| json::obj([("sha256", d.into())]));
        api::envelope(r)
    })
}

/// Identity digests of `(kind, relative path)` entries under `root`, read as the verifier reads
/// them (`provenance::digests_under`): `{"sha256": [...]}` envelope, in entry order.
#[pyfunction]
fn provenance_digests(py: Python<'_>, root: PathBuf, entries: Vec<(String, String)>) -> String {
    py.detach(|| {
        let r = entries
            .iter()
            .enumerate()
            .map(|(i, (kind, path))| {
                provenance::ArtifactKind::from_name(kind)
                    .map(|k| (k, path.as_str()))
                    .ok_or_else(|| {
                        Error::at(
                            dhrithi_core::error::Code::InvalidRequest,
                            format!("$.artifacts[{i}].kind"),
                            format!("unknown artifact kind {kind:?}"),
                        )
                    })
            })
            .collect::<Result<Vec<_>, Error>>()
            .and_then(|e| provenance::digests_under(&root, &e))
            .map(|d| {
                json::obj([(
                    "sha256",
                    json::Value::Array(d.into_iter().map(Into::into).collect()),
                )])
            });
        api::envelope(r)
    })
}

/// Semantic diff of two bundles, optionally against a migration record: envelope.
#[pyfunction]
#[pyo3(signature = (old, new, migration=None))]
fn semantic_diff(py: Python<'_>, old: &[u8], new: &[u8], migration: Option<&[u8]>) -> String {
    py.detach(|| api::envelope(provenance::semantic_diff(old, new, migration)))
}

/// Register the ledger functions and classes on the native module.
pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(digest_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(canonical_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(canonical_text, m)?)?;
    m.add_function(wrap_pyfunction!(check_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(check_many, m)?)?;
    m.add_function(wrap_pyfunction!(digest_many, m)?)?;
    m.add_function(wrap_pyfunction!(coverage_many, m)?)?;
    m.add_function(wrap_pyfunction!(record_many, m)?)?;
    m.add_function(wrap_pyfunction!(open_store, m)?)?;
    m.add_class::<ImportBatch>()?;
    m.add_function(wrap_pyfunction!(budget_reserve, m)?)?;
    m.add_function(wrap_pyfunction!(budget_observe, m)?)?;
    m.add_function(wrap_pyfunction!(budget_grant_epoch, m)?)?;
    m.add_function(wrap_pyfunction!(budget_state, m)?)?;
    m.add_function(wrap_pyfunction!(record_one, m)?)?;
    m.add_function(wrap_pyfunction!(provenance_verify, m)?)?;
    m.add_function(wrap_pyfunction!(provenance_manifest, m)?)?;
    m.add_function(wrap_pyfunction!(artifact_digest, m)?)?;
    m.add_function(wrap_pyfunction!(provenance_digests, m)?)?;
    m.add_function(wrap_pyfunction!(semantic_diff, m)?)?;
    Ok(())
}
