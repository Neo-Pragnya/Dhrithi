//! JSON-text entry points for the Stage B signal modules (`DHR-OBS`, `DHR-SLO`, `DHR-BIND`,
//! `DHR-REGRESS`). Same envelope as [`crate::api`]: `{"ok": true, "result": ...}` or
//! `{"ok": false, "error": {...}}`.
//!
//! [`run`] takes an operation name and one JSON document; [`dispatch`] picks the operation from
//! the document's `schema`. Both parse the document once with the strict reader.

use crate::api::envelope;
use crate::bind::{self, ResultLedger};
use crate::error::{Code, Error, Result};
use crate::json::{self, Limits, Value};
use crate::{obs, regress, slo};

/// Every stateless operation: (operation name, request schema).
pub const OPERATIONS: &[(&str, &str)] = &[
    ("obs_window", obs::WINDOW_SCHEMA),
    ("obs_events", obs::EVENTS_SCHEMA),
    ("obs_series", obs::SERIES_SCHEMA),
    ("slo_window", slo::WINDOW_SCHEMA),
    ("slo_alert", slo::ALERT_SCHEMA),
    ("slo_experiment", slo::EXPERIMENT_SCHEMA),
    ("slo_fixtures", slo::FIXTURES_SCHEMA),
    ("slo_series", slo::SERIES_SCHEMA),
    ("bind", bind::REQUEST_SCHEMA),
    ("regress_sanitize", regress::CANDIDATE_SCHEMA),
    ("regress_case", regress::CASE_EVALUATION_SCHEMA),
    ("regress_manifest", regress::MANIFEST_SCHEMA),
    ("causal_check", regress::CAUSAL_SCHEMA),
];

fn call(operation: &str, v: &Value) -> Result<Value> {
    match operation {
        "obs_window" => obs::project_window(v),
        "obs_events" => obs::normalize_events(v),
        "obs_series" => obs::project_series(v),
        "slo_window" => slo::evaluate_window(v),
        "slo_alert" => slo::evaluate_alert(v),
        "slo_experiment" => slo::evaluate_experiment(v),
        "slo_fixtures" => slo::evaluate_fixtures(v),
        "slo_series" => slo::evaluate_series(v),
        "bind" => bind::bind(v),
        "regress_sanitize" => regress::sanitize(v),
        "regress_case" => regress::evaluate_case(v),
        "regress_manifest" => regress::evaluate_manifest(v),
        "causal_check" => regress::causal_check(v),
        other => Err(Error::at(
            Code::InvalidRequest,
            "$.operation",
            format!("unknown signals operation {other:?}"),
        )),
    }
}

/// Run one named operation on a JSON document.
pub fn run(operation: &str, text: &str) -> String {
    envelope(json::parse_with(text, Limits::BATCH).and_then(|v| call(operation, &v)))
}

/// The operation for a request schema, if any.
pub fn operation_for(schema: &str) -> Option<&'static str> {
    OPERATIONS
        .iter()
        .find(|(_, s)| *s == schema)
        .map(|(op, _)| *op)
}

/// Run the operation named by the document's `schema`.
pub fn dispatch(text: &str) -> String {
    envelope(json::parse_with(text, Limits::BATCH).and_then(|v| {
        let schema = v.get("schema").and_then(Value::as_str).unwrap_or("");
        match operation_for(schema) {
            Some(op) => call(op, &v),
            None => Err(Error::at(
                Code::UnsupportedMajor,
                "$.schema",
                format!("no signals operation reads schema {schema:?}"),
            )),
        }
    }))
}

/// Record an oracle review in a book (`book` empty for a new book).
pub fn review_oracle(book: &str, review: &str) -> String {
    envelope((|| {
        let b = if book.is_empty() {
            Value::Null
        } else {
            json::parse_with(book, Limits::BATCH)?
        };
        let r = json::parse_with(review, Limits::RECORD)?;
        regress::review_oracle(&b, &r)
    })())
}

/// Bind under a run ID through a ledger (executes at most once per run ID).
pub fn bind_run(ledger: &dyn ResultLedger, run_id: &str, request: &str) -> String {
    envelope(
        json::parse_with(request, Limits::BATCH).and_then(|v| bind::bind_run(ledger, run_id, &v)),
    )
}

/// Read-only result retrieval by run ID (never executes).
pub fn bind_result(ledger: &dyn ResultLedger, run_id: &str) -> String {
    envelope(bind::run_result(ledger, run_id))
}
