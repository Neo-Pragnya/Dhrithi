//! JSON-text entry points: every function takes UTF-8 JSON documents and returns one JSON
//! envelope string, `{"ok": true, "result": ...}` or `{"ok": false, "error": {"code", "family",
//! "message", "issues": [...]}}`. The Python bridge is a thin wrapper over these.

use crate::error::{Error, Result};
use crate::json::{self, obj, Limits, Value};
use crate::store::{EventKey, EvidenceStore, Scope};
use crate::{admission, compile, coverage, import, verdict, wire};

fn issues_value(e: &Error) -> Value {
    Value::Array(
        e.issues
            .iter()
            .map(|i| {
                obj([
                    ("code", i.code.as_str().into()),
                    ("path", i.path.clone().into()),
                    ("message", i.message.clone().into()),
                ])
            })
            .collect(),
    )
}

/// Wrap a result in the envelope.
pub fn envelope(r: Result<Value>) -> String {
    json::to_string(&match r {
        Ok(v) => obj([("ok", true.into()), ("result", v)]),
        Err(e) => obj([
            ("ok", false.into()),
            (
                "error",
                obj([
                    ("code", e.code.as_str().into()),
                    ("family", e.code.family().into()),
                    ("message", e.message.clone().into()),
                    ("issues", issues_value(&e)),
                ]),
            ),
        ]),
    })
}

/// Strictly parse `text`; the result is the value (keys sorted).
pub fn loads_strict(text: &str) -> String {
    envelope(json::parse_with(text, Limits::BATCH))
}

/// Canonical text and digest of a JSON document: `{"canonical", "sha256"}`.
pub fn canonical(text: &str) -> String {
    // One pass from the text (same bytes and errors as parse + serialize; see json::canonicalize).
    envelope(json::canonicalize(text.as_bytes(), Limits::BATCH).map(|c| {
        let d = json::sha256_hex(&c);
        let c = String::from_utf8(c).unwrap_or_default();
        obj([("canonical", c.into()), ("sha256", d.into())])
    }))
}

/// Validate a v1 record. `kind` is `contract`, `receipt`, `decision` or empty (infer from `schema`).
/// Invalid input is a report (`valid: false`), not an error.
pub fn validate(text: &str, kind: &str) -> String {
    let report =
        |record: Option<&Value>, kind: Option<wire::Kind>, issues: Vec<crate::error::Issue>| {
            let schema = wire::report_schema(record, kind, &issues);
            let e = Error::from_issues("", issues);
            obj([
                ("valid", e.issues.is_empty().into()),
                ("kind", kind.map(wire::Kind::name).into()),
                ("schema", schema.as_deref().into()),
                ("issues", issues_value(&e)),
            ])
        };
    let wanted = if kind.is_empty() {
        None
    } else {
        match wire::Kind::from_name(kind) {
            Some(k) => Some(k),
            None => {
                return envelope(Err(Error::at(
                    crate::error::Code::InvalidRequest,
                    "$.kind",
                    format!("kind {kind:?} is not contract, receipt or decision"),
                )))
            }
        }
    };
    envelope(Ok(match json::parse_with(text, Limits::RECORD) {
        Err(e) => report(None, wanted, e.issues),
        Ok(v) => match wanted.or_else(|| wire::Kind::infer(&v)) {
            Some(k) => report(Some(&v), Some(k), wire::validate(&v, k)),
            None => report(
                Some(&v),
                None,
                vec![
                    wire::check_major(&v, "dhrithi.<contract|receipt|decision>/1", "$")
                        .unwrap_or_else(|| {
                            crate::error::Issue::new(
                                crate::error::Code::UnsupportedMajor,
                                "$.schema",
                                "unknown record kind",
                            )
                        }),
                ],
            ),
        },
    }))
}

/// Compile a requirement set for a release reference.
pub fn compile(requirements: &str, release: &str) -> String {
    envelope((|| {
        let r = json::parse_with(requirements, Limits::BATCH)?;
        let rel = json::parse_with(release, Limits::RECORD)?;
        Ok(compile::compile(&r, &rel)?.to_value())
    })())
}

/// Compare a bundle with a target's declared capabilities.
pub fn compatibility(bundle: &str, target: &str) -> String {
    envelope((|| {
        let b = json::parse_with(bundle, Limits::RECORD)?;
        let t = json::parse_with(target, Limits::BATCH)?;
        compile::compatibility(&b, &t)
    })())
}

/// Assess coverage. `events` is a JSON array of decision events, or empty for none.
pub fn assess_coverage(bundle: &str, receipt: &str, deployment_id: &str, events: &str) -> String {
    envelope(assess_coverage_report(bundle, receipt, deployment_id, events).map(|r| r.to_value()))
}

/// [`assess_coverage`] returning the report itself (or the error the envelope would carry), for a
/// binding that hands the report's fields over without writing and re-reading JSON text.
pub fn assess_coverage_report(
    bundle: &str,
    receipt: &str,
    deployment_id: &str,
    events: &str,
) -> Result<coverage::Report> {
    let cached = cached_bundle(bundle)?;
    let r = json::parse_with(receipt, Limits::RECORD)?;
    let ev = if events.is_empty() {
        None
    } else {
        let v = json::parse_with(events, Limits::BATCH)?;
        match v {
            Value::Array(items) => Some(items),
            other => {
                return Err(Error::at(
                    crate::error::Code::InvalidType,
                    "$.events",
                    format!("expected an array, found {}", other.type_name()),
                ))
            }
        }
    };
    let (b, prepared) = (&cached.0, cached.1.as_ref());
    coverage::assess_prepared(b, prepared, &r, deployment_id, ev.as_deref())
}

/// A parsed bundle and, when it is a shape-valid v1 contract, its validated form and digest.
type CachedBundle = std::sync::Arc<(Value, Option<crate::import::JoinBundle>)>;

/// The parsed form of `text`, reusing the previous call's when the bundle text is the same.
///
/// A caller assessing many receipts one call at a time against one bundle would otherwise read,
/// validate and digest the same bundle on every call. One entry is kept per process; it is keyed by
/// the exact bundle text, so a different text is always read afresh, and the report is identical
/// either way (the prepared path is the one [`crate::batch::coverage_many`] uses).
fn cached_bundle(text: &str) -> Result<CachedBundle> {
    static LAST: std::sync::Mutex<Option<(String, CachedBundle)>> = std::sync::Mutex::new(None);
    if let Ok(guard) = LAST.lock() {
        if let Some((t, b)) = guard.as_ref() {
            if t == text {
                return Ok(std::sync::Arc::clone(b));
            }
        }
    }
    let v = json::parse_with(text, Limits::RECORD)?;
    let prepared = crate::import::JoinBundle::new(&v).ok();
    let b: CachedBundle = std::sync::Arc::new((v, prepared));
    if let Ok(mut guard) = LAST.lock() {
        *guard = Some((text.to_owned(), std::sync::Arc::clone(&b)));
    }
    Ok(b)
}

/// Evaluate admission from `{"current", "increment", "limit_inclusive"}`.
pub fn evaluate_admission(request: &str) -> String {
    envelope((|| {
        let v = json::parse_with(request, Limits::RECORD)?;
        let get = |k: &str| {
            v.get(k).and_then(Value::as_int).ok_or_else(|| {
                Error::at(
                    crate::error::Code::InvalidType,
                    format!("$.{k}"),
                    format!("{k} must be an integer"),
                )
            })
        };
        Ok(
            admission::evaluate(get("current")?, get("increment")?, get("limit_inclusive")?)?
                .to_value(),
        )
    })())
}

/// Aggregate a verdict request.
pub fn aggregate_verdict(request: &str) -> String {
    envelope((|| {
        let v = json::parse_with(request, Limits::BATCH)?;
        Ok(verdict::from_value(&v)?.to_value())
    })())
}

/// Validate a scope from its parts.
pub fn scope(tenant: &str, deployment_id: Option<&str>) -> Result<Scope> {
    Scope::new(tenant, deployment_id)
}

/// Import one event (`bundle` empty for no join).
pub fn record_event(store: &dyn EvidenceStore, event: &str, bundle: &str) -> String {
    envelope((|| {
        let b = if bundle.is_empty() {
            None
        } else {
            Some(json::parse_with(bundle, Limits::RECORD)?)
        };
        Ok(import::record_event(store, event, b.as_ref())?.to_value())
    })())
}

/// The logical event for `(producer, event_id)` in the handle's scope, or null.
pub fn get_event(store: &dyn EvidenceStore, producer: &str, event_id: &str) -> String {
    envelope((|| {
        let key = EventKey {
            schema_major: 1,
            producer: producer.to_owned(),
            event_id: event_id.to_owned(),
        };
        Ok(match store.get(&key)? {
            None => Value::Null,
            Some(e) => stored_value(&e)?,
        })
    })())
}

fn stored_value(e: &crate::store::StoredEvent) -> Result<Value> {
    let mut receipt = e.receipt_value();
    if let Value::Object(m) = &mut receipt {
        m.insert("payload".into(), json::parse(&e.payload)?);
    }
    Ok(receipt)
}

/// Every logical event, conflict record and rejection in the handle's scope.
pub fn dump(store: &dyn EvidenceStore) -> String {
    envelope((|| {
        let events = store
            .events()?
            .iter()
            .map(stored_value)
            .collect::<Result<Vec<_>>>()?;
        let conflicts = store
            .conflicts()?
            .iter()
            .map(|c| {
                let mut v = c.to_value();
                if let Value::Object(m) = &mut v {
                    m.insert(
                        "conflicting_payload".into(),
                        json::parse(&c.conflicting_payload)?,
                    );
                }
                Ok(v)
            })
            .collect::<Result<Vec<_>>>()?;
        let rejections: Vec<Value> = store.rejections()?.iter().map(|r| r.to_value()).collect();
        Ok(obj([
            ("scope", store.scope().to_value()),
            ("events", Value::Array(events)),
            ("conflicts", Value::Array(conflicts)),
            ("rejections", Value::Array(rejections)),
        ]))
    })())
}
