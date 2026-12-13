//! The contract compiler (`DHR-COMPILE`): a requirement set and a release reference become a
//! `dhrithi.contract/1` bundle, and a bundle is compared with a target's declared capabilities.
//!
//! Requirement set (an input type, not a wire record):
//!
//! ```json
//! {"subject": "guide-agent",
//!  "sources": [{"id": "GUIDE-17", "revision": "r7"}],
//!  "obligations": [{"rule_id": "retrieval-attempt-ceiling", "source": "GUIDE-17",
//!                   "operation": "retrieve", "scope": "root_run", "unit": "reserved_attempts",
//!                   "enforcement_point": "before_dispatch", "mode": "enforce",
//!                   "bound": {"comparison": "<=", "limit": 3}}]}
//! ```
//!
//! Compilation resolves each `source` to `id@revision`, turns an exclusive bound `< n` into the
//! inclusive ceiling `n - 1`, and fails on anything the v1 profile cannot express or that would
//! change the decision if guessed (a missing comparison, an unknown source, a unit outside the
//! profile). Duplicate rule identifiers are rejected before anything is canonicalized. Rules are
//! emitted sorted by `rule_id`, so the bundle and its digest do not depend on input order.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{canonical_string, content_digest, obj, Value};
use crate::wire::{self, Fields};
use std::collections::{BTreeMap, BTreeSet};

const SET_FIELDS: &[&str] = &["subject", "sources", "obligations"];
const SOURCE_FIELDS: &[&str] = &["id", "revision"];
const OBLIGATION_FIELDS: &[&str] = &[
    "rule_id",
    "source",
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "mode",
    "bound",
];
const BOUND_FIELDS: &[&str] = &["comparison", "limit"];
const RELEASE_FIELDS: &[&str] = &["release_id"];

/// A compiled bundle with its canonical text and digest.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Compiled {
    /// The `dhrithi.contract/1` object.
    pub bundle: Value,
    /// Its canonical text.
    pub canonical: String,
    /// SHA-256 of the canonical text.
    pub bundle_sha256: String,
}

impl Compiled {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("bundle", self.bundle.clone()),
            ("bundle_sha256", self.bundle_sha256.clone().into()),
        ])
    }
}

fn profile_value(
    o: &Fields<'_>,
    key: &str,
    supported: &str,
    code: Code,
    path: &str,
    is: &mut Vec<Issue>,
) -> Option<String> {
    let s = o.string(key, is)?;
    if s == supported {
        Some(s.to_owned())
    } else {
        is.push(Issue::new(
            code,
            format!("{path}.{key}"),
            format!(
                "{key} {s:?} cannot be expressed in {}; it supports {supported:?}",
                wire::CONTRACT_SCHEMA
            ),
        ));
        None
    }
}

/// Compile a requirement set for a release.
pub fn compile(requirements: &Value, release: &Value) -> Result<Compiled> {
    let mut is = Vec::new();
    let release_id = Fields::open(release, "$.release", RELEASE_FIELDS, &mut is)
        .and_then(|f| f.ident("release_id", &mut is).map(str::to_owned));
    let Some(f) = Fields::open(requirements, "$.requirements", SET_FIELDS, &mut is) else {
        return Err(Error::from_issues("requirement set is not an object", is));
    };
    let subject = f.ident("subject", &mut is).map(str::to_owned);

    // Sources: id -> revision; a repeated id with another revision is ambiguous.
    let mut sources: BTreeMap<String, String> = BTreeMap::new();
    for (i, item) in f
        .array("sources", &mut is)
        .unwrap_or_default()
        .iter()
        .enumerate()
    {
        let p = f.item_path("sources", i);
        if let Some(sf) = Fields::open(item, &p, SOURCE_FIELDS, &mut is) {
            let id = sf.ident("id", &mut is);
            let rev = sf.ident("revision", &mut is);
            if let (Some(id), Some(rev)) = (id, rev) {
                match sources.get(id) {
                    Some(prev) if prev != rev => is.push(Issue::new(
                        Code::AmbiguousSource,
                        format!("{p}.revision"),
                        format!("source {id:?} is declared with revisions {prev:?} and {rev:?}"),
                    )),
                    _ => {
                        sources.insert(id.to_owned(), rev.to_owned());
                    }
                }
            }
        }
    }

    let obligations = f.array("obligations", &mut is).unwrap_or_default();
    // Duplicate rule IDs first: rejected before any rule is projected or canonicalized.
    let mut seen = BTreeSet::new();
    let mut dupes = Vec::new();
    for (i, item) in obligations.iter().enumerate() {
        if let Some(id) = item.get("rule_id").and_then(Value::as_str) {
            if !seen.insert(id) {
                dupes.push(Issue::new(
                    Code::DuplicateRuleId,
                    format!("$.requirements.obligations[{i}].rule_id"),
                    format!("rule_id {id:?} appears more than once in the requirement set"),
                ));
            }
        }
    }
    if !dupes.is_empty() {
        return Err(Error::from_issues("duplicate rule identifiers", dupes));
    }

    let mut rules: BTreeMap<String, Value> = BTreeMap::new();
    for (i, item) in obligations.iter().enumerate() {
        let p = f.item_path("obligations", i);
        let Some(o) = Fields::open(item, &p, OBLIGATION_FIELDS, &mut is) else {
            continue;
        };
        let rule_id = o.ident("rule_id", &mut is);
        let source = o.ident("source", &mut is).and_then(|s| {
            let resolved = if let Some(rev) = sources.get(s) {
                Some(format!("{s}@{rev}"))
            } else {
                // Already pinned as id@revision and matching a declared source.
                s.rsplit_once('@')
                    .filter(|(id, rev)| sources.get(*id).is_some_and(|r| r == rev))
                    .map(|_| s.to_owned())
            };
            if resolved.is_none() {
                is.push(Issue::new(
                    Code::UnresolvedSource,
                    format!("{p}.source"),
                    format!("source {s:?} is not declared in sources"),
                ));
            }
            resolved
        });
        let operation = o.ident("operation", &mut is);
        let scope = profile_value(&o, "scope", "root_run", Code::UnsupportedScope, &p, &mut is);
        let unit = profile_value(
            &o,
            "unit",
            "reserved_attempts",
            Code::UnsupportedUnit,
            &p,
            &mut is,
        );
        let point = profile_value(
            &o,
            "enforcement_point",
            "before_dispatch",
            Code::UnsupportedEnforcementPoint,
            &p,
            &mut is,
        );
        let mode = profile_value(&o, "mode", "enforce", Code::UnsupportedMode, &p, &mut is);
        let limit = o.required("bound", &mut is).and_then(|b| {
            let bp = format!("{p}.bound");
            let bf = Fields::open(b, &bp, BOUND_FIELDS, &mut is)?;
            let limit = bf.int("limit", 0, &mut is);
            let cmp = match b.get("comparison") {
                None => {
                    is.push(Issue::new(
                        Code::AmbiguousBoundary,
                        format!("{bp}.comparison"),
                        "the bound does not say whether the limit is inclusive (<=) or exclusive (<)",
                    ));
                    None
                }
                Some(_) => bf.string("comparison", &mut is),
            };
            match (cmp?, limit?) {
                ("<=", n) => Some(n),
                ("<", 0) => {
                    is.push(Issue::new(
                        Code::UnsatisfiableBound,
                        format!("{bp}.limit"),
                        "no non-negative count is below 0",
                    ));
                    None
                }
                ("<", n) => Some(n - 1),
                (other, _) => {
                    is.push(Issue::new(
                        Code::UnsupportedComparison,
                        format!("{bp}.comparison"),
                        format!("comparison {other:?} is not <= or <"),
                    ));
                    None
                }
            }
        });
        if let (Some(id), Some(src), Some(op), Some(sc), Some(un), Some(pt), Some(md), Some(lim)) =
            (rule_id, source, operation, scope, unit, point, mode, limit)
        {
            rules.insert(
                id.to_owned(),
                obj([
                    ("rule_id", id.into()),
                    ("source_id", src.into()),
                    ("operation", op.into()),
                    ("scope", sc.into()),
                    ("unit", un.into()),
                    ("enforcement_point", pt.into()),
                    ("required_mode", md.into()),
                    ("limit_inclusive", lim.into()),
                ]),
            );
        }
    }
    if !is.is_empty() {
        let compile_issue = is.iter().position(|i| i.code.family() == "compile");
        // Lead with a compile-family issue when there is one, so the error class names the cause.
        if let Some(pos) = compile_issue {
            let lead = is.remove(pos);
            is.insert(0, lead);
        }
        return Err(Error::from_issues(
            "the requirement set does not compile",
            is,
        ));
    }
    let (Some(subject), Some(release_id)) = (subject, release_id) else {
        return Err(Error::at(
            Code::InvalidRequest,
            "$",
            "missing subject or release",
        ));
    };
    let bundle = obj([
        ("schema", wire::CONTRACT_SCHEMA.into()),
        ("subject", subject.into()),
        ("release_id", release_id.into()),
        ("rules", Value::Array(rules.into_values().collect())),
    ]);
    // Self-check: the compiler only emits bundles its own validator accepts.
    wire::contract(&bundle, "$.bundle")?;
    Ok(Compiled {
        canonical: canonical_string(&bundle)?,
        bundle_sha256: content_digest(&bundle)?,
        bundle,
    })
}

// ── compile-to-target capability matrix ─────────────────────────────────────────────────────

const TARGET_FIELDS: &[&str] = &["target_id", "version", "capabilities"];
const CAPABILITY_FIELDS: &[&str] = &["operation", "scope", "unit", "enforcement_point", "modes"];

struct Capability {
    operation: String,
    scope: String,
    unit: String,
    enforcement_point: String,
    modes: Vec<String>,
}

/// Compare a bundle with a target's declared capabilities.
///
/// Target: `{"target_id", "version", "capabilities": [{"operation", "scope", "unit",
/// "enforcement_point", "modes": ["enforce", "observe"]}]}`. Each rule gets `preventive` (the target
/// can enforce it exactly), `observation_only` (the target can observe the same quantity) or
/// `unsupported`, with the mismatched fields of the closest capability.
pub fn compatibility(bundle: &Value, target: &Value) -> Result<Value> {
    let contract = wire::contract(bundle, "$.bundle")?;
    let digest = content_digest(bundle)?;
    let mut is = Vec::new();
    let Some(tf) = Fields::open(target, "$.target", TARGET_FIELDS, &mut is) else {
        return Err(Error::from_issues("target is not an object", is));
    };
    let target_id = tf.ident("target_id", &mut is).map(str::to_owned);
    let version = tf.ident("version", &mut is).map(str::to_owned);
    let mut caps = Vec::new();
    for (i, item) in tf
        .array("capabilities", &mut is)
        .unwrap_or_default()
        .iter()
        .enumerate()
    {
        let p = tf.item_path("capabilities", i);
        let Some(cf) = Fields::open(item, &p, CAPABILITY_FIELDS, &mut is) else {
            continue;
        };
        let operation = cf.ident("operation", &mut is);
        let scope = cf.ident("scope", &mut is);
        let unit = cf.ident("unit", &mut is);
        let point = cf.ident("enforcement_point", &mut is);
        let mut modes = Vec::new();
        if let Some(list) = cf.array("modes", &mut is) {
            for (j, m) in list.iter().enumerate() {
                match m.as_str() {
                    Some(s) if wire::RECEIPT_MODES.contains(&s) => modes.push(s.to_owned()),
                    _ => is.push(Issue::new(
                        Code::InvalidValue,
                        format!("{p}.modes[{j}]"),
                        format!("mode must be one of {:?}", wire::RECEIPT_MODES),
                    )),
                }
            }
        }
        if let (Some(o), Some(s), Some(u), Some(e)) = (operation, scope, unit, point) {
            caps.push(Capability {
                operation: o.to_owned(),
                scope: s.to_owned(),
                unit: u.to_owned(),
                enforcement_point: e.to_owned(),
                modes,
            });
        }
    }
    if !is.is_empty() {
        return Err(Error::from_issues("target declaration is invalid", is));
    }

    let mut rows = Vec::new();
    let (mut preventive, mut observed) = (0u64, 0u64);
    for rule in &contract.rules {
        let fields = |c: &Capability| -> Vec<(&'static str, String, String)> {
            [
                ("operation", &rule.operation, &c.operation),
                ("unit", &rule.unit, &c.unit),
                ("scope", &rule.scope, &c.scope),
                (
                    "enforcement_point",
                    &rule.enforcement_point,
                    &c.enforcement_point,
                ),
            ]
            .into_iter()
            .filter(|(_, r, o)| r != o)
            .map(|(f, r, o)| (f, r.clone(), o.clone()))
            .collect()
        };
        let can = |c: &Capability, mode: &str| c.modes.iter().any(|m| m == mode);
        let exact = caps
            .iter()
            .any(|c| fields(c).is_empty() && can(c, &rule.required_mode));
        let observable = caps.iter().any(|c| {
            fields(c).iter().all(|(f, _, _)| *f == "enforcement_point") && can(c, "observe")
        });
        let outcome = if exact {
            preventive += 1;
            "preventive"
        } else if observable {
            observed += 1;
            "observation_only"
        } else {
            "unsupported"
        };
        // Name what differs from the closest capability (fewest mismatched fields).
        let mismatches: Vec<Value> = if exact {
            Vec::new()
        } else {
            match caps
                .iter()
                .min_by_key(|c| fields(c).len() * 2 + usize::from(!can(c, &rule.required_mode)))
            {
                None => vec![obj([
                    ("field", "operation".into()),
                    ("required", rule.operation.clone().into()),
                    ("offered", Value::Null),
                ])],
                Some(c) => {
                    let mut m: Vec<Value> = fields(c)
                        .into_iter()
                        .map(|(f, r, o)| {
                            obj([
                                ("field", f.into()),
                                ("required", r.into()),
                                ("offered", o.into()),
                            ])
                        })
                        .collect();
                    if !can(c, &rule.required_mode) {
                        m.push(obj([
                            ("field", "mode".into()),
                            ("required", rule.required_mode.clone().into()),
                            ("offered", Value::from(c.modes.clone())),
                        ]));
                    }
                    m
                }
            }
        };
        rows.push(obj([
            ("rule_id", rule.rule_id.clone().into()),
            ("source_id", rule.source_id.clone().into()),
            ("outcome", outcome.into()),
            ("mismatches", Value::Array(mismatches)),
        ]));
    }
    let total = u64::try_from(contract.rules.len()).unwrap_or(u64::MAX);
    Ok(obj([
        ("target_id", target_id.into()),
        ("version", version.into()),
        ("bundle_sha256", digest.into()),
        ("compatible", (preventive == total).into()),
        ("rules", Value::Array(rows)),
        (
            "preventive",
            obj([("covered", preventive.into()), ("total", total.into())]),
        ),
        (
            "observational",
            obj([("covered", observed.into()), ("total", total.into())]),
        ),
    ]))
}
