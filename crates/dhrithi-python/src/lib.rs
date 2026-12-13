//! PyO3 bridge: JSON text in, one JSON envelope string out, over `dhrithi_core::api`.
//! The Python package in `python/dhrithi` adds typed classes but never re-implements a rule.
//! Every call releases the GIL.

use dhrithi_core::api;
use dhrithi_core::store::memory::MemoryStore;
use dhrithi_core::store::sqlite::SqliteStore;
use dhrithi_core::store::EvidenceStore;
use pyo3::prelude::*;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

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

// Observation windows, SLO evaluation, capability binding and regression cases.

/// Run one stateless signals operation (`obs_window`, `slo_window`, `bind`, ...) on JSON text.
#[pyfunction]
fn signal(py: Python<'_>, operation: &str, text: &str) -> String {
    py.detach(|| dhrithi_core::signals_api::run(operation, text))
}

/// Run the signals operation named by the document's `schema`.
#[pyfunction]
fn signal_dispatch(py: Python<'_>, text: &str) -> String {
    py.detach(|| dhrithi_core::signals_api::dispatch(text))
}

/// Record an oracle review in a book (`book` empty for a new book).
#[pyfunction]
fn review_oracle(py: Python<'_>, book: &str, review: &str) -> String {
    py.detach(|| dhrithi_core::signals_api::review_oracle(book, review))
}

/// Run-ID ledger for capability binding: executes at most once per run ID. A call without a store
/// uses the in-process results; a call with one keeps results in that evidence store (persistent
/// for SQLite). `executions` counts the executions performed through this ledger.
#[pyclass(frozen, module = "dhrithi._native")]
struct BindingLedger {
    memory: dhrithi_core::bind::MemoryLedger,
    executions: AtomicU64,
}

#[pymethods]
impl BindingLedger {
    #[new]
    fn new() -> Self {
        BindingLedger {
            memory: dhrithi_core::bind::MemoryLedger::new(),
            executions: AtomicU64::new(0),
        }
    }

    #[pyo3(signature = (run_id, request, store=None))]
    fn bind(
        &self,
        py: Python<'_>,
        run_id: &str,
        request: &str,
        store: Option<&Bound<'_, Store>>,
    ) -> String {
        match store {
            None => py.detach(|| {
                let out = dhrithi_core::signals_api::bind_run(&self.memory, run_id, request);
                self.executions.store(
                    dhrithi_core::bind::ResultLedger::executions(&self.memory),
                    Ordering::Relaxed,
                );
                out
            }),
            Some(s) => {
                let inner: &dyn EvidenceStore = s.get().inner.as_ref();
                py.detach(|| {
                    dhrithi_core::signals_api::bind_run_in_store(
                        inner,
                        &self.executions,
                        run_id,
                        request,
                    )
                })
            }
        }
    }

    #[pyo3(signature = (run_id, store=None))]
    fn result(&self, py: Python<'_>, run_id: &str, store: Option<&Bound<'_, Store>>) -> String {
        match store {
            None => py.detach(|| dhrithi_core::signals_api::bind_result(&self.memory, run_id)),
            Some(s) => {
                let inner: &dyn EvidenceStore = s.get().inner.as_ref();
                py.detach(|| dhrithi_core::signals_api::bind_result_in_store(inner, run_id))
            }
        }
    }

    #[getter]
    fn executions(&self) -> u64 {
        self.executions.load(Ordering::Relaxed)
    }
}

fn register_signals(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(signal, m)?)?;
    m.add_function(wrap_pyfunction!(signal_dispatch, m)?)?;
    m.add_function(wrap_pyfunction!(review_oracle, m)?)?;
    m.add_class::<BindingLedger>()?;
    Ok(())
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
    ledger::register(m)?;
    register_signals(m)?;
    Ok(())
}

// Bytes and batch entry points, the budget ledger and the evidence verifier.
mod ledger;
