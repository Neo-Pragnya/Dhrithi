//! Decision import (`DHR-WIRE` AC03–AC05): validate, optionally join to a bundle, then hand the
//! canonical event to the store's atomic boundary.
//!
//! Order: strict parse → schema major → shape (including action against its own limit) → store
//! scope → bundle join (when a bundle is supplied) → canonical digest → atomic import. Any
//! rejection is returned as an error *and* written to the store's rejection log with its reason
//! code and the SHA-256 of the raw text (never the payload).

use crate::error::{Code, Error, Issue, Result};
use crate::json::{self, canonical_string, sha256_hex, Limits, Value};
use crate::store::{EventKey, EvidenceStore, Imported, Rejection};
use crate::wire::{self, Decision};

/// Check that a decision joins to `bundle`: same digest, subject and release, and a rule with the
/// same identifier, operation, scope, unit, enforcement point and limit.
pub fn join(decision: &Decision, bundle: &Value) -> Result<()> {
    let contract = wire::contract(bundle, "$.bundle")?;
    let digest = json::content_digest(bundle)?;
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
    check("bundle_sha256", &digest, &decision.bundle_sha256);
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
