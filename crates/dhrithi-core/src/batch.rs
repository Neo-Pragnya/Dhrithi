//! Bytes-in and batch entry points.
//!
//! These take the raw JSON bytes of records as received and return small Rust values (a digest,
//! a validity flag with its issues, an import outcome) instead of a JSON envelope, so a binding
//! can hand a caller the few fields it needs and build a rich report only on request. Batches
//! cross the boundary once; independent records are processed in parallel and results keep the
//! input order. Every answer is the one the single-record functions in [`crate::api`] give.

use crate::coverage::{self, Report};
use crate::error::{Code, Error, Issue, Result};
use crate::import::{map_ordered, JoinBundle};
use crate::json::{self, Limits, Value};
use crate::wire::{self, Kind};

/// Canonical bytes of JSON text, strict read and canonical form in one pass, under the same bound
/// as [`crate::api::canonical`] (16 MiB).
pub fn canonical(text: &[u8]) -> Result<Vec<u8>> {
    json::canonicalize(text, Limits::BATCH)
}

/// SHA-256 of the canonical bytes of JSON text, in one pass (the digest [`crate::api::canonical`]
/// reports for the same text).
pub fn digest(text: &[u8]) -> Result<String> {
    json::digest_text(text, Limits::BATCH)
}

/// [`digest`] for many documents, in input order.
pub fn digest_many(texts: &[&[u8]]) -> Vec<Result<String>> {
    map_ordered(texts, |t| digest(t))
}

/// The lean result of validating one record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Checked {
    /// True when the record is a valid v1 record of `kind`.
    pub valid: bool,
    /// The record kind validated against (given, or inferred from `schema`).
    pub kind: Option<Kind>,
    /// The schema the report shows ([`wire::report_schema`]): the record's own value when it was
    /// refused because of it, else the schema of `kind`; `None` without a kind.
    pub schema: Option<std::borrow::Cow<'static, str>>,
    /// Canonical digest of the record when it passed the strict reader (valid or not).
    pub sha256: Option<String>,
    /// Every issue found (empty when valid), as [`crate::api::validate`] reports them.
    pub issues: Vec<Issue>,
}

/// Validate one record given as bytes: strict read, closed-schema validation and canonical
/// digest from one parse. The issues equal those of [`crate::api::validate`] for the same text.
pub fn check(text: &[u8], kind: Option<Kind>) -> Checked {
    check_with(text, kind, true)
}

/// [`check`], computing the digest only when `digest` is set.
pub fn check_with(text: &[u8], kind: Option<Kind>, digest: bool) -> Checked {
    let parsed = std::str::from_utf8(text)
        .map_err(|e| {
            Error::at(
                Code::InvalidJson,
                "$",
                format!("document is not UTF-8 (byte {})", e.valid_up_to()),
            )
        })
        .and_then(|t| json::parse_with(t, Limits::RECORD));
    let v = match parsed {
        Err(e) => {
            return Checked {
                valid: false,
                kind,
                schema: wire::report_schema(None, kind, &e.issues),
                sha256: None,
                issues: e.issues,
            }
        }
        Ok(v) => v,
    };
    // The parsed tree is inside the profile: serialize it without re-checking.
    let sha256 = digest.then(|| json::sha256_hex(json::to_string(&v).as_bytes()));
    let (kind, issues) = match kind.or_else(|| Kind::infer(&v)) {
        Some(k) => (Some(k), wire::validate(&v, k)),
        None => (
            None,
            vec![
                wire::check_major(&v, "dhrithi.<contract|receipt|decision>/1", "$").unwrap_or_else(
                    || Issue::new(Code::UnsupportedMajor, "$.schema", "unknown record kind"),
                ),
            ],
        ),
    };
    Checked {
        valid: issues.is_empty(),
        kind,
        schema: wire::report_schema(Some(&v), kind, &issues),
        sha256,
        issues,
    }
}

/// [`check`] for many records, in input order.
pub fn check_many(texts: &[&[u8]], kind: Option<Kind>) -> Vec<Checked> {
    map_ordered(texts, |t| check(t, kind))
}

/// Assess many receipts, each at its expected deployment, against one bundle that is read,
/// validated and digested once. Each item's result equals [`coverage::assess`] for that receipt.
/// An unreadable bundle is an error for the whole call.
pub fn coverage_many(bundle: &[u8], items: &[(&[u8], &str)]) -> Result<Vec<Result<Report>>> {
    let text = std::str::from_utf8(bundle).map_err(|e| {
        Error::at(
            Code::InvalidJson,
            "$",
            format!("document is not UTF-8 (byte {})", e.valid_up_to()),
        )
    })?;
    let b = json::parse_with(text, Limits::RECORD)?;
    // A shape-valid v1 bundle is prepared once; any other bundle goes through the full path per
    // receipt so its report (major, shape) is exactly the single-call one.
    let prepared = JoinBundle::new(&b).ok();
    Ok(map_ordered(items, |(receipt, deployment)| {
        let r = std::str::from_utf8(receipt)
            .map_err(|e| {
                Error::at(
                    Code::InvalidJson,
                    "$",
                    format!("document is not UTF-8 (byte {})", e.valid_up_to()),
                )
            })
            .and_then(|t| json::parse_with(t, Limits::RECORD))?;
        coverage::assess_prepared(&b, prepared.as_ref(), &r, deployment, None)
    }))
}

/// The JSON form of a list of issues (as in a validation report).
pub fn issues_value(issues: &[Issue]) -> Value {
    Value::Array(
        issues
            .iter()
            .map(|i| {
                json::obj([
                    ("code", i.code.as_str().into()),
                    ("path", i.path.clone().into()),
                    ("message", i.message.clone().into()),
                ])
            })
            .collect(),
    )
}
