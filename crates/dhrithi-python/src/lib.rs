//! PyO3 bridge: JSON text in, one JSON envelope string out, over `dhrithi_core::api`.
//! The Python package in `python/dhrithi` adds typed classes but never re-implements a rule.
//! Every call releases the GIL.

use dhrithi_core::api;
use dhrithi_core::store::memory::MemoryStore;
use dhrithi_core::store::sqlite::SqliteStore;
use dhrithi_core::store::EvidenceStore;
use pyo3::prelude::*;
use std::path::PathBuf;

/// Package version (from the Cargo workspace).
#[pyfunction]
fn version() -> &'static str {
    dhrithi_core::VERSION
}

/// Store format version written by this build.
#[pyfunction]
fn store_format_version() -> i64 {
    dhrithi_core::store::sqlite::FORMAT_VERSION
}

#[pyfunction]
fn loads_strict(py: Python<'_>, text: &str) -> String {
    py.detach(|| api::loads_strict(text))
}

#[pyfunction]
fn canonical(py: Python<'_>, text: &str) -> String {
    py.detach(|| api::canonical(text))
}

#[pyfunction]
fn validate(py: Python<'_>, text: &str, kind: &str) -> String {
    py.detach(|| api::validate(text, kind))
}

#[pyfunction]
fn compile_contract(py: Python<'_>, requirements: &str, release: &str) -> String {
    py.detach(|| api::compile(requirements, release))
}

#[pyfunction]
fn compatibility(py: Python<'_>, bundle: &str, target: &str) -> String {
    py.detach(|| api::compatibility(bundle, target))
}

#[pyfunction]
fn assess_coverage(
    py: Python<'_>,
    bundle: &str,
    receipt: &str,
    deployment_id: &str,
    events: &str,
) -> String {
    py.detach(|| api::assess_coverage(bundle, receipt, deployment_id, events))
}

#[pyfunction]
fn evaluate_admission(py: Python<'_>, request: &str) -> String {
    py.detach(|| api::evaluate_admission(request))
}

#[pyfunction]
fn aggregate_verdict(py: Python<'_>, request: &str) -> String {
    py.detach(|| api::aggregate_verdict(request))
}

/// A scoped evidence store handle (in memory or a SQLite file).
#[pyclass(frozen, module = "dhrithi._native")]
struct Store {
    inner: Box<dyn EvidenceStore>,
}

#[pymethods]
impl Store {
    /// Open a store. `path` None keeps it in memory. Returns (store, None) or (None, error envelope).
    #[staticmethod]
    #[pyo3(signature = (path, tenant, deployment_id=None))]
    fn open(
        py: Python<'_>,
        path: Option<PathBuf>,
        tenant: &str,
        deployment_id: Option<&str>,
    ) -> (Option<Store>, Option<String>) {
        let r = py.detach(|| {
            let scope = api::scope(tenant, deployment_id)?;
            Ok::<Box<dyn EvidenceStore>, dhrithi_core::error::Error>(match path {
                None => Box::new(MemoryStore::new(scope)),
                Some(p) => Box::new(SqliteStore::open(&p, scope)?),
            })
        });
        match r {
            Ok(inner) => (Some(Store { inner }), None),
            Err(e) => (None, Some(api::envelope(Err(e)))),
        }
    }

    fn record(&self, py: Python<'_>, event: &str, bundle: &str) -> String {
        py.detach(|| api::record_event(self.inner.as_ref(), event, bundle))
    }

    fn get(&self, py: Python<'_>, producer: &str, event_id: &str) -> String {
        py.detach(|| api::get_event(self.inner.as_ref(), producer, event_id))
    }

    fn dump(&self, py: Python<'_>) -> String {
        py.detach(|| api::dump(self.inner.as_ref()))
    }
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(store_format_version, m)?)?;
    m.add_function(wrap_pyfunction!(loads_strict, m)?)?;
    m.add_function(wrap_pyfunction!(canonical, m)?)?;
    m.add_function(wrap_pyfunction!(validate, m)?)?;
    m.add_function(wrap_pyfunction!(compile_contract, m)?)?;
    m.add_function(wrap_pyfunction!(compatibility, m)?)?;
    m.add_function(wrap_pyfunction!(assess_coverage, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_admission, m)?)?;
    m.add_function(wrap_pyfunction!(aggregate_verdict, m)?)?;
    m.add_class::<Store>()?;
    // --- ledger (Stage B) ---
    ledger::register(m)?;
    Ok(())
}

// --- ledger (Stage B) ---
mod ledger;
