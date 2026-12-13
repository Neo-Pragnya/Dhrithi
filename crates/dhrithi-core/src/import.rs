//! Decision import (`DHR-WIRE` AC03–AC05): validate, optionally join to a bundle, then hand the
//! canonical event to the store's atomic boundary.
//!
//! Order: strict parse → schema major → shape (including action against its own limit) → store
//! scope → bundle join (when a bundle is supplied) → canonical digest → atomic import. Any
//! rejection is returned as an error *and* written to the store's rejection log with its reason
//! code and the SHA-256 of the raw text (never the payload).

use crate::error::{Code, Error, Issue, Result};
use crate::json::{self, canonical_string, sha256_hex, Limits, Value};
use crate::store::{BatchDone, BatchOp, EventKey, EvidenceStore, Imported, Rejection, Scope};
use crate::wire::{self, Contract, Decision};
use rayon::prelude::*;

/// A bundle validated and digested once, for joining many events.
#[derive(Debug, Clone)]
pub struct JoinBundle {
    pub(crate) contract: Contract,
    pub(crate) digest: String,
}

impl JoinBundle {
    /// Validate the bundle (at `$.bundle`) and compute its digest.
    pub fn new(bundle: &Value) -> Result<Self> {
        let contract = wire::contract(bundle, "$.bundle")?;
        let digest = json::content_digest(bundle)?;
        Ok(JoinBundle { contract, digest })
    }
}

/// Check that a decision joins to `bundle`: same digest, subject and release, and a rule with the
/// same identifier, operation, scope, unit, enforcement point and limit.
pub fn join(decision: &Decision, bundle: &Value) -> Result<()> {
    join_prepared(decision, &JoinBundle::new(bundle)?)
}

/// [`join`] against a prepared bundle.
pub fn join_prepared(decision: &Decision, bundle: &JoinBundle) -> Result<()> {
    let contract = &bundle.contract;
    let digest = &bundle.digest;
    let mut is = Vec::new();
    let mut check = |field: &str, expected: &str, found: &str| {
        if expected != found {
            is.push(Issue::new(
                Code::BundleJoinFailed,
                format!("$.event.{field}"),
                format!("event {field} {found:?} does not match bundle {expected:?}"),
            ));
        }
    };
    check("bundle_sha256", digest, &decision.bundle_sha256);
    check("subject", &contract.subject, &decision.subject);
    check("release_id", &contract.release_id, &decision.release_id);
    match contract
        .rules
        .iter()
        .find(|r| r.rule_id == decision.rule_id)
    {
        None => check("rule_id", "<a rule of the bundle>", &decision.rule_id),
        Some(rule) => {
            check("operation", &rule.operation, &decision.operation);
            check("scope", &rule.scope, &decision.scope);
            check("unit", &rule.unit, &decision.unit);
            check(
                "enforcement_point",
                &rule.enforcement_point,
                &decision.enforcement_point,
            );
            check(
                "limit_inclusive",
                &rule.limit_inclusive.to_string(),
                &decision.limit_inclusive.to_string(),
            );
        }
    }
    if is.is_empty() {
        Ok(())
    } else {
        Err(Error::from_issues(
            "the event does not join to the bundle",
            is,
        ))
    }
}

fn reject(store: &dyn EvidenceStore, raw: &str, parsed: Option<&Value>, err: Error) -> Error {
    let scope = store.scope();
    let id = |k: &str| {
        parsed
            .and_then(|v| v.get(k))
            .and_then(Value::as_str)
            .filter(|s| wire::is_identifier(s))
            .map(str::to_owned)
    };
    let rejection = Rejection {
        rejection_id: 0,
        tenant: scope.tenant.clone(),
        deployment_scope: scope.deployment_scope().to_owned(),
        code: err.code.as_str().to_owned(),
        producer: id("producer"),
        event_id: id("event_id"),
        raw_sha256: sha256_hex(raw.as_bytes()),
        message: err.message.clone(),
    };
    match store.reject(rejection) {
        Ok(_) => err,
        // A failing rejection log is reported, but the original reason still leads.
        Err(store_err) => {
            let mut err = err;
            err.issues.extend(store_err.issues);
            err
        }
    }
}

/// Import one decision event given as JSON text.
pub fn record_event(
    store: &dyn EvidenceStore,
    raw: &str,
    bundle: Option<&Value>,
) -> Result<Imported> {
    let value = match json::parse_with(raw, Limits::RECORD) {
        Ok(v) => v,
        Err(e) => return Err(reject(store, raw, None, e)),
    };
    record_value(store, raw, &value, bundle)
}

/// Import one already-parsed decision event (`raw` is the delivered text, used for the rejection digest).
pub fn record_value(
    store: &dyn EvidenceStore,
    raw: &str,
    value: &Value,
    bundle: Option<&Value>,
) -> Result<Imported> {
    let decision = match wire::decision(value, "$") {
        Ok(d) => d,
        Err(e) => return Err(reject(store, raw, Some(value), e)),
    };
    if let Some(pinned) = &store.scope().deployment_id {
        if &decision.deployment_id != pinned {
            let e = Error::at(
                Code::OutOfScope,
                "$.deployment_id",
                format!(
                    "event deployment {:?} is outside the store scope {pinned:?}",
                    decision.deployment_id
                ),
            );
            return Err(reject(store, raw, Some(value), e));
        }
    }
    if let Some(b) = bundle {
        if let Err(e) = join(&decision, b) {
            return Err(reject(store, raw, Some(value), e));
        }
    }
    let canonical = canonical_string(value)?;
    let digest = sha256_hex(canonical.as_bytes());
    let key = EventKey {
        schema_major: 1,
        producer: decision.producer,
        event_id: decision.event_id,
    };
    store.import(&key, &digest, &canonical)
}

// --- ledger (Stage B): batch import ---

/// One event prepared for the store: the import step, or the rejection to log and its error.
#[derive(Debug, Clone)]
pub enum Prepared {
    /// A valid, in-scope, joined event in canonical form.
    Import {
        /// Redelivery key.
        key: EventKey,
        /// Canonical digest.
        digest: String,
        /// Canonical payload.
        canonical: String,
    },
    /// A rejected delivery.
    Reject(Rejection, Error),
}

fn rejection_for(scope: &Scope, raw: &[u8], parsed: Option<&Value>, err: &Error) -> Rejection {
    let id = |k: &str| {
        parsed
            .and_then(|v| v.get(k))
            .and_then(Value::as_str)
            .filter(|s| wire::is_identifier(s))
            .map(str::to_owned)
    };
    Rejection {
        rejection_id: 0,
        tenant: scope.tenant.clone(),
        deployment_scope: scope.deployment_scope().to_owned(),
        code: err.code.as_str().to_owned(),
        producer: id("producer"),
        event_id: id("event_id"),
        raw_sha256: sha256_hex(raw),
        message: err.message.clone(),
    }
}

/// Validate, scope-check, join and canonicalize one delivered event, in the order
/// [`record_event`] uses, without touching the store. Pure, so many run in parallel.
pub fn prepare(scope: &Scope, raw: &[u8], bundle: Option<&Result<JoinBundle>>) -> Prepared {
    let reject = |parsed: Option<&Value>, e: Error| {
        Prepared::Reject(rejection_for(scope, raw, parsed, &e), e)
    };
    let text = match std::str::from_utf8(raw) {
        Ok(t) => t,
        Err(e) => {
            return reject(
                None,
                Error::at(
                    Code::InvalidJson,
                    "$",
                    format!("document is not UTF-8 (byte {})", e.valid_up_to()),
                ),
            )
        }
    };
    let value = match json::parse_with(text, Limits::RECORD) {
        Ok(v) => v,
        Err(e) => return reject(None, e),
    };
    let decision = match wire::decision(&value, "$") {
        Ok(d) => d,
        Err(e) => return reject(Some(&value), e),
    };
    if let Some(pinned) = &scope.deployment_id {
        if &decision.deployment_id != pinned {
            let e = Error::at(
                Code::OutOfScope,
                "$.deployment_id",
                format!(
                    "event deployment {:?} is outside the store scope {pinned:?}",
                    decision.deployment_id
                ),
            );
            return reject(Some(&value), e);
        }
    }
    match bundle {
        None => {}
        Some(Err(e)) => return reject(Some(&value), e.clone()),
        Some(Ok(b)) => {
            if let Err(e) = join_prepared(&decision, b) {
                return reject(Some(&value), e);
            }
        }
    }
    // The parsed value is inside the profile by construction: serialize without re-checking.
    let canonical = json::to_string(&value);
    let digest = sha256_hex(canonical.as_bytes());
    Prepared::Import {
        key: EventKey {
            schema_major: 1,
            producer: decision.producer,
            event_id: decision.event_id,
        },
        digest,
        canonical,
    }
}

/// Below this many records a batch is prepared on the calling thread.
const PARALLEL_MIN: usize = 64;

/// Run `f` over `items`, in parallel when the batch is large enough; order is kept.
pub fn map_ordered<T: Sync, R: Send>(items: &[T], f: impl Fn(&T) -> R + Sync + Send) -> Vec<R> {
    if items.len() < PARALLEL_MIN {
        items.iter().map(f).collect()
    } else {
        items.par_iter().with_min_len(16).map(f).collect()
    }
}

/// Import many delivered events: each is prepared independently (in parallel for large
/// batches), then the store applies every import and rejection in input order in one atomic
/// step (one transaction for SQLite). Outcomes are in input order and follow exactly the rules of
/// [`record_event`]: a later copy of a key in the same batch is a duplicate or a conflict of the
/// earlier one. A store failure fails the whole batch and nothing of it is kept.
pub fn record_many(
    store: &dyn EvidenceStore,
    raws: &[&[u8]],
    bundle: Option<&Value>,
) -> Result<Vec<Result<Imported>>> {
    let joined = bundle.map(JoinBundle::new);
    let scope = store.scope().clone();
    let prepared = map_ordered(raws, |raw| prepare(&scope, raw, joined.as_ref()));
    let mut errors = Vec::with_capacity(prepared.len());
    let ops: Vec<BatchOp> = prepared
        .into_iter()
        .map(|p| match p {
            Prepared::Import {
                key,
                digest,
                canonical,
            } => {
                errors.push(None);
                BatchOp::Import {
                    key,
                    payload_sha256: digest,
                    payload: canonical,
                }
            }
            Prepared::Reject(r, e) => {
                errors.push(Some(e));
                BatchOp::Reject(r)
            }
        })
        .collect();
    let done = store.apply_batch(ops)?;
    Ok(done
        .into_iter()
        .zip(errors)
        .map(|(d, e)| match (d, e) {
            (BatchDone::Imported(i), _) => Ok(i),
            (BatchDone::Rejected(_), Some(e)) => Err(e),
            (BatchDone::Rejected(_), None) => Err(Error::at(
                Code::StoreFailure,
                "$",
                "rejection without an error",
            )),
        })
        .collect())
}
