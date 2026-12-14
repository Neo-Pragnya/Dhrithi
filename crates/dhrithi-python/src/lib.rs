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

/// One reason: `(code, field, expected, found)`.
type ReasonTuple = (&'static str, String, Option<String>, Option<String>);
/// One rule: `(rule_id, source_id, assessment, [(field, required, claimed)], exercised)`.
type RuleTuple = (
    String,
    String,
    &'static str,
    Vec<(&'static str, String, String)>,
    Option<u64>,
);
/// The coverage report as tuples, fields in the order of `CoverageReport`.
type CoverageTuple = (
    &'static str,
    String,
    Option<String>,
    Vec<ReasonTuple>,
    Vec<RuleTuple>,
    Option<(u64, u64)>,
    Option<(u64, u64)>,
    [(&'static str, &'static str); 3],
    Option<u64>,
);

/// [`assess_coverage`], lean: `(report tuple, None)` or `(None, error envelope)`. The report's
/// fields cross as tuples, so no JSON text is written here and parsed again in Python.
#[pyfunction]
fn assess_coverage_lean(
    py: Python<'_>,
    bundle: &str,
    receipt: &str,
    deployment_id: &str,
    events: &str,
) -> (Option<CoverageTuple>, Option<String>) {
    let r = py.detach(|| api::assess_coverage_report(bundle, receipt, deployment_id, events));
    match r {
        Err(e) => (None, Some(api::envelope(Err(e)))),
        Ok(rep) => {
            let evidence = rep.evidence();
            let ratio = |r: Option<dhrithi_core::coverage::Ratio>| r.map(|r| (r.covered, r.total));
            let reasons = rep
                .reasons
                .into_iter()
                .map(|r| (r.code, r.field, r.expected, r.found))
                .collect();
            let rules = rep
                .rules
                .into_iter()
                .map(|r| {
                    let mismatches = r
                        .mismatches
                        .into_iter()
                        .map(|m| (m.field, m.required, m.claimed))
                        .collect();
                    (
                        r.rule_id,
                        r.source_id,
                        r.assessment.as_str(),
                        mismatches,
                        r.exercised,
                    )
                })
                .collect();
            let lean = (
                rep.status.as_str(),
                rep.deployment_id,
                rep.bundle_sha256,
                reasons,
                rules,
                ratio(rep.preventive),
                ratio(rep.observational),
                evidence,
                rep.unmatched_events,
            );
            (Some(lean), None)
        }
    }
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

/// One SLO window, lean: `(window_id, status, eligible, bad, burn, definition_sha256, record)` where
/// `burn` is `(numerator, denominator, reduced, decimal)` or None and `record` is the full result as
/// JSON text (parsed by Python only when asked for), or `(None, error envelope)` as the last slot.
#[allow(clippy::type_complexity)]
#[pyfunction]
fn slo_window_lean(
    py: Python<'_>,
    text: &str,
) -> (
    Option<(
        String,
        String,
        i64,
        i64,
        Option<(Option<i64>, Option<i64>, String, Option<String>)>,
        String,
        String,
    )>,
    Option<String>,
) {
    use dhrithi_core::json::{self, Limits, Value};
    let r = py.detach(|| {
        json::parse_with(text, Limits::BATCH).and_then(|v| dhrithi_core::slo::evaluate_window(&v))
    });
    match r {
        Err(e) => (None, Some(api::envelope(Err(e)))),
        Ok(d) => {
            let s = |v: Option<&Value>| v.and_then(Value::as_str).unwrap_or("").to_owned();
            let w = d.get("window");
            let at = |k: &str| w.and_then(|w| w.get(k));
            let count = |k: &str| {
                at("counts")
                    .and_then(|c| c.get(k))
                    .and_then(Value::as_int)
                    .unwrap_or(0)
            };
            let burn = d
                .get("burn_rate")
                .filter(|b| !matches!(b, Value::Null))
                .map(|b| {
                    (
                        b.get("numerator").and_then(Value::as_int),
                        b.get("denominator").and_then(Value::as_int),
                        s(b.get("reduced")),
                        b.get("decimal").and_then(Value::as_str).map(str::to_owned),
                    )
                });
            let sha = s(d.get("definition").and_then(|x| x.get("sha256")));
            let lean = (
                s(at("window_id")),
                s(at("status")),
                count("eligible"),
                count("bad"),
                burn,
                sha,
                json::to_string(&d),
            );
            (Some(lean), None)
        }
    }
}

/// JSON text of a plain Python value (dict with `str` keys, list, tuple, `str`, `int` within
/// 64 bits, `bool`, None), or None for anything else, so the caller falls back to the general
/// conversion and its exact error reporting. ASCII escapes only; a non-ASCII string or a float
/// falls back too (the native reader rejects both, with its own codes, on the general path).
#[pyfunction]
fn dumps_plain(value: &Bound<'_, PyAny>) -> Option<String> {
    fn walk(v: &Bound<'_, PyAny>, out: &mut String, depth: usize) -> Option<()> {
        use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};
        if depth > 256 {
            return None;
        }
        if v.is_none() {
            out.push_str("null");
        } else if let Ok(b) = v.cast::<PyBool>() {
            out.push_str(if b.is_true() { "true" } else { "false" });
        } else if let Ok(i) = v.cast::<PyInt>() {
            let n: i64 = i.extract().ok()?;
            out.push_str(&n.to_string());
        } else if let Ok(s) = v.cast::<PyString>() {
            string(s.to_str().ok()?, out)?;
        } else if let Ok(d) = v.cast::<PyDict>() {
            out.push('{');
            for (k, (key, item)) in d.iter().enumerate() {
                if k > 0 {
                    out.push(',');
                }
                string(key.cast::<PyString>().ok()?.to_str().ok()?, out)?;
                out.push(':');
                walk(&item, out, depth + 1)?;
            }
            out.push('}');
        } else if let Ok(l) = v.cast::<PyList>() {
            out.push('[');
            for (k, item) in l.iter().enumerate() {
                if k > 0 {
                    out.push(',');
                }
                walk(&item, out, depth + 1)?;
            }
            out.push(']');
        } else if let Ok(l) = v.cast::<PyTuple>() {
            out.push('[');
            for (k, item) in l.iter().enumerate() {
                if k > 0 {
                    out.push(',');
                }
                walk(&item, out, depth + 1)?;
            }
            out.push(']');
        } else {
            return None;
        }
        Some(())
    }
    fn string(s: &str, out: &mut String) -> Option<()> {
        if !s.is_ascii() {
            return None;
        }
        out.push('"');
        // Copy runs of bytes that need no escape at once; the escapes are unchanged.
        let mut start = 0;
        for (i, c) in s.bytes().enumerate() {
            let escape = match c {
                b'"' => "\\\"",
                b'\\' => "\\\\",
                b'\n' => "\\n",
                b'\r' => "\\r",
                b'\t' => "\\t",
                c if c < 0x20 || c == 0x7f => "",
                _ => continue,
            };
            out.push_str(&s[start..i]);
            if escape.is_empty() {
                out.push_str(&format!("\\u{c:04x}"));
            } else {
                out.push_str(escape);
            }
            start = i + 1;
        }
        out.push_str(&s[start..]);
        out.push('"');
        Some(())
    }
    let mut out = String::with_capacity(256);
    walk(value, &mut out, 0).map(|()| out)
}

fn register_signals(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(slo_window_lean, m)?)?;
    m.add_function(wrap_pyfunction!(dumps_plain, m)?)?;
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
    m.add_function(wrap_pyfunction!(assess_coverage_lean, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_admission, m)?)?;
    m.add_function(wrap_pyfunction!(aggregate_verdict, m)?)?;
    m.add_class::<Store>()?;
    ledger::register(m)?;
    register_signals(m)?;
    Ok(())
}

// Bytes and batch entry points, the budget ledger and the evidence verifier.
mod ledger;
