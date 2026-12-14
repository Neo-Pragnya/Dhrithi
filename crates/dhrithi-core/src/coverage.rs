//! Capability coverage (`DHR-WIRE`, `DHR-COMPILE`): does a runtime's receipt claim the semantics
//! every rule of the loaded bundle requires, at the expected deployment?
//!
//! Order of evaluation: schema major (bundle, then receipt) → shape → identity (subject, release,
//! bundle digest, expected deployment) → per-rule semantics (operation, unit, scope, enforcement
//! point, required mode). Identity is bound before any rule is compared, so evidence for another
//! bundle or deployment never enters the passing numerator.
//!
//! The report keeps three assessments apart: *supported* (the receipt claims the semantics),
//! *exercised* (decision events demonstrate a case; only when events are supplied) and *complete*
//! (every dispatch intercepted; this needs runtime evidence Dhrithi does not receive, so it is
//! always `not_assessed`).

use crate::error::{Code, Error, Issue, Result};
use crate::import::JoinBundle;
use crate::json::{content_digest, obj, Value};
use crate::wire::{self, Claim, Contract, Decision, Receipt, Rule};
use std::collections::BTreeMap;

/// Overall coverage status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    /// Every rule is claimed with the required semantics under the bound identity.
    Supported,
    /// Identity binds, but at least one rule is missing, mismatched or claimed in another mode.
    InsufficientCoverage,
    /// The receipt is for another subject, release, bundle digest or deployment.
    IdentityMismatch,
    /// The bundle or receipt names a schema major this reader does not support.
    UnsupportedMajor,
}

impl Status {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Status::Supported => "supported",
            Status::InsufficientCoverage => "insufficient_coverage",
            Status::IdentityMismatch => "identity_mismatch",
            Status::UnsupportedMajor => "unsupported_major",
        }
    }
}

/// Per-rule assessment.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Assessment {
    /// Claimed with the required mode and semantics.
    Supported,
    /// Claimed in `observe` mode for the same operation, unit and scope: observational evidence only.
    ObserveOnly,
    /// Claimed, but with a mismatched field or mode `unsupported`.
    Unsupported,
    /// The receipt has no claim for the rule.
    NotClaimed,
    /// Not compared because identity did not bind.
    NotEvaluated,
}

impl Assessment {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Assessment::Supported => "supported",
            Assessment::ObserveOnly => "observe_only",
            Assessment::Unsupported => "unsupported",
            Assessment::NotClaimed => "not_claimed",
            Assessment::NotEvaluated => "not_evaluated",
        }
    }
}

/// A field whose claimed value differs from the rule's required value.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Mismatch {
    /// Field name (`operation`, `unit`, `scope`, `enforcement_point`, `mode`).
    pub field: &'static str,
    /// Required by the rule.
    pub required: String,
    /// Claimed by the receipt.
    pub claimed: String,
}

/// A report-level reason (identity, major, unknown claim).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Reason {
    /// Stable reason code.
    pub code: &'static str,
    /// The field or record concerned.
    pub field: String,
    /// Expected value, when there is one.
    pub expected: Option<String>,
    /// Found value, when there is one.
    pub found: Option<String>,
}

/// Coverage of one rule.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RuleCoverage {
    /// Rule identifier.
    pub rule_id: String,
    /// Source requirement.
    pub source_id: String,
    /// Assessment.
    pub assessment: Assessment,
    /// Mismatched fields (empty unless `unsupported` or `observe_only`).
    pub mismatches: Vec<Mismatch>,
    /// Matching decision events; `None` when no events were supplied (not assessed).
    pub exercised: Option<u64>,
}

/// A numerator over a denominator that never shrinks silently.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Ratio {
    /// Rules meeting the criterion.
    pub covered: u64,
    /// Rules the criterion applies to.
    pub total: u64,
}

/// The coverage report.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Report {
    /// Overall status.
    pub status: Status,
    /// Expected deployment the receipt was assessed against.
    pub deployment_id: String,
    /// Digest computed from the bundle (None when the bundle major is unsupported).
    pub bundle_sha256: Option<String>,
    /// Report-level reasons.
    pub reasons: Vec<Reason>,
    /// Per-rule coverage in bundle order (empty when the major is unsupported).
    pub rules: Vec<RuleCoverage>,
    /// Preventive coverage: rules requiring `enforce` that are supported. None when not computable.
    pub preventive: Option<Ratio>,
    /// Observational coverage: preventive rules for which only observation is claimed.
    pub observational: Option<Ratio>,
    /// Number of supplied events that matched no rule under the bound identity.
    pub unmatched_events: Option<u64>,
}

impl Report {
    /// What each assessment rests on, as `(assessment, basis)` pairs in key order: *complete* is
    /// never assessed here, *exercised* only when events were supplied, *supported* is the
    /// receipt's claim.
    pub fn evidence(&self) -> [(&'static str, &'static str); 3] {
        let exercised = if self.unmatched_events.is_some() {
            "assessed_from_events"
        } else {
            "not_assessed"
        };
        [
            ("complete", "not_assessed"),
            ("exercised", exercised),
            ("supported", "claimed_by_receipt"),
        ]
    }

    /// JSON form.
    pub fn to_value(&self) -> Value {
        let ratio = |r: Option<Ratio>| {
            r.map_or(Value::Null, |r| {
                obj([("covered", r.covered.into()), ("total", r.total.into())])
            })
        };
        obj([
            ("status", self.status.as_str().into()),
            ("deployment_id", self.deployment_id.clone().into()),
            ("bundle_sha256", self.bundle_sha256.clone().into()),
            (
                "reasons",
                Value::Array(
                    self.reasons
                        .iter()
                        .map(|r| {
                            obj([
                                ("code", r.code.into()),
                                ("field", r.field.clone().into()),
                                ("expected", r.expected.clone().into()),
                                ("found", r.found.clone().into()),
                            ])
                        })
                        .collect(),
                ),
            ),
            (
                "rules",
                Value::Array(
                    self.rules
                        .iter()
                        .map(|r| {
                            obj([
                                ("rule_id", r.rule_id.clone().into()),
                                ("source_id", r.source_id.clone().into()),
                                ("assessment", r.assessment.as_str().into()),
                                (
                                    "mismatches",
                                    Value::Array(
                                        r.mismatches
                                            .iter()
                                            .map(|m| {
                                                obj([
                                                    ("field", m.field.into()),
                                                    ("required", m.required.clone().into()),
                                                    ("claimed", m.claimed.clone().into()),
                                                ])
                                            })
                                            .collect(),
                                    ),
                                ),
                                ("exercised", r.exercised.into()),
                            ])
                        })
                        .collect(),
                ),
            ),
            ("preventive", ratio(self.preventive)),
            ("observational", ratio(self.observational)),
            (
                "evidence",
                Value::Object(
                    self.evidence()
                        .into_iter()
                        .map(|(k, v)| (k.to_owned(), v.into()))
                        .collect(),
                ),
            ),
            ("unmatched_events", self.unmatched_events.into()),
        ])
    }
}

fn compare(rule: &Rule, claim: &Claim) -> Vec<Mismatch> {
    let pairs: [(&'static str, &str, &str); 5] = [
        ("operation", &rule.operation, &claim.operation),
        ("unit", &rule.unit, &claim.unit),
        ("scope", &rule.scope, &claim.scope),
        (
            "enforcement_point",
            &rule.enforcement_point,
            &claim.enforcement_point,
        ),
        ("mode", &rule.required_mode, &claim.mode),
    ];
    pairs
        .into_iter()
        .filter(|(_, r, c)| r != c)
        .map(|(field, r, c)| Mismatch {
            field,
            required: r.to_owned(),
            claimed: c.to_owned(),
        })
        .collect()
}

fn assess_rule(rule: &Rule, claim: Option<&Claim>) -> (Assessment, Vec<Mismatch>) {
    let Some(claim) = claim else {
        return (Assessment::NotClaimed, Vec::new());
    };
    let mismatches = compare(rule, claim);
    if mismatches.is_empty() {
        return (Assessment::Supported, mismatches);
    }
    // Observation of the same quantity (operation, unit, scope) at any point is observational
    // evidence; it never counts toward preventive coverage.
    let observe_only = claim.mode == "observe"
        && mismatches
            .iter()
            .all(|m| matches!(m.field, "mode" | "enforcement_point"));
    if observe_only {
        (Assessment::ObserveOnly, mismatches)
    } else {
        (Assessment::Unsupported, mismatches)
    }
}

fn event_matches(
    rule: &Rule,
    contract: &Contract,
    digest: &str,
    deployment: &str,
    e: &Decision,
) -> bool {
    e.subject == contract.subject
        && e.release_id == contract.release_id
        && e.bundle_sha256 == digest
        && e.deployment_id == deployment
        && e.rule_id == rule.rule_id
        && e.operation == rule.operation
        && e.scope == rule.scope
        && e.unit == rule.unit
        && e.enforcement_point == rule.enforcement_point
        && e.limit_inclusive == rule.limit_inclusive
}

/// Assess a receipt against a bundle at the expected deployment.
///
/// `events`, when given, are validated decision events used to count exercised cases.
/// Returns an error for a shape-invalid bundle, receipt or event (after the major check).
pub fn assess(
    bundle: &Value,
    receipt: &Value,
    expected_deployment: &str,
    events: Option<&[Value]>,
) -> Result<Report> {
    assess_prepared(bundle, None, receipt, expected_deployment, events)
}

/// [`assess`] with the bundle's validated contract and digest computed once by the caller
/// (`prepared` must come from [`JoinBundle::new`] on the same `bundle`); used by batch assessment.
pub fn assess_prepared(
    bundle: &Value,
    prepared: Option<&JoinBundle>,
    receipt: &Value,
    expected_deployment: &str,
    events: Option<&[Value]>,
) -> Result<Report> {
    if !wire::is_identifier(expected_deployment) {
        return Err(Error::at(
            Code::InvalidIdentifier,
            "$.deployment_id",
            "expected deployment must be an identifier",
        ));
    }
    // 1. schema major, before anything else
    let majors: Vec<Issue> = [
        wire::check_major(bundle, wire::CONTRACT_SCHEMA, "$.bundle"),
        wire::check_major(receipt, wire::RECEIPT_SCHEMA, "$.receipt"),
    ]
    .into_iter()
    .flatten()
    .collect();
    if !majors.is_empty() {
        return Ok(Report {
            status: Status::UnsupportedMajor,
            deployment_id: expected_deployment.to_owned(),
            bundle_sha256: None,
            reasons: majors
                .into_iter()
                .map(|i| Reason {
                    code: Code::UnsupportedMajor.as_str(),
                    field: i.path,
                    expected: None,
                    found: None,
                })
                .collect(),
            rules: Vec::new(),
            preventive: None,
            observational: None,
            unmatched_events: None,
        });
    }
    // 2. shape (a prepared bundle is borrowed, not copied)
    let read;
    let contract = match prepared {
        Some(p) => Ok(&p.contract),
        None => match wire::contract(bundle, "$.bundle") {
            Ok(c) => {
                read = c;
                Ok(&read)
            }
            Err(e) => Err(e),
        },
    };
    let rec = wire::receipt(receipt, "$.receipt");
    let (contract, rec): (&Contract, Receipt) = match (contract, rec) {
        (Ok(c), Ok(r)) => (c, r),
        (c, r) => {
            let mut issues = Vec::new();
            for e in [c.err(), r.err()].into_iter().flatten() {
                issues.extend(e.issues);
            }
            return Err(Error::from_issues(
                "coverage input is not shape-valid",
                issues,
            ));
        }
    };
    let decisions: Option<Vec<Decision>> = match events {
        None => None,
        Some(list) => {
            let mut out = Vec::new();
            for (i, e) in list.iter().enumerate() {
                out.push(wire::decision(e, &format!("$.events[{i}]"))?);
            }
            Some(out)
        }
    };
    let digest = match prepared {
        Some(p) => p.digest.clone(),
        None => content_digest(bundle)?,
    };
    let total = u64::try_from(contract.rules.len()).unwrap_or(u64::MAX);
    let preventive_total = u64::try_from(
        contract
            .rules
            .iter()
            .filter(|r| r.required_mode == "enforce")
            .count(),
    )
    .unwrap_or(u64::MAX);

    // 3. identity
    let mut reasons = Vec::new();
    let identity: [(&str, &str, &str); 4] = [
        ("subject", &contract.subject, &rec.subject),
        ("release_id", &contract.release_id, &rec.release_id),
        ("bundle_sha256", &digest, &rec.bundle_sha256),
        ("deployment_id", expected_deployment, &rec.deployment_id),
    ];
    for (field, expected, found) in identity {
        if expected != found {
            reasons.push(Reason {
                code: "identity_mismatch",
                field: field.to_owned(),
                expected: Some(expected.to_owned()),
                found: Some(found.to_owned()),
            });
        }
    }
    if !reasons.is_empty() {
        return Ok(Report {
            status: Status::IdentityMismatch,
            deployment_id: expected_deployment.to_owned(),
            bundle_sha256: Some(digest),
            reasons,
            rules: contract
                .rules
                .iter()
                .map(|r| RuleCoverage {
                    rule_id: r.rule_id.clone(),
                    source_id: r.source_id.clone(),
                    assessment: Assessment::NotEvaluated,
                    mismatches: Vec::new(),
                    exercised: None,
                })
                .collect(),
            preventive: Some(Ratio {
                covered: 0,
                total: preventive_total,
            }),
            observational: Some(Ratio {
                covered: 0,
                total: preventive_total,
            }),
            unmatched_events: None,
        });
    }

    // 4. per-rule semantics
    let claims: BTreeMap<&str, &Claim> = rec
        .coverage
        .iter()
        .map(|c| (c.rule_id.as_str(), c))
        .collect();
    let rule_ids: std::collections::BTreeSet<&str> =
        contract.rules.iter().map(|r| r.rule_id.as_str()).collect();
    for c in &rec.coverage {
        if !rule_ids.contains(c.rule_id.as_str()) {
            reasons.push(Reason {
                code: "unknown_rule_claimed",
                field: format!("receipt.coverage.{}", c.rule_id),
                expected: None,
                found: Some(c.rule_id.clone()),
            });
        }
    }
    let mut matched_events = 0u64;
    let mut rules = Vec::new();
    for rule in &contract.rules {
        let (assessment, mismatches) =
            assess_rule(rule, claims.get(rule.rule_id.as_str()).copied());
        let exercised = decisions.as_ref().map(|ds| {
            let n = ds
                .iter()
                .filter(|e| event_matches(rule, contract, &digest, expected_deployment, e))
                .count();
            u64::try_from(n).unwrap_or(u64::MAX)
        });
        matched_events += exercised.unwrap_or(0);
        rules.push(RuleCoverage {
            rule_id: rule.rule_id.clone(),
            source_id: rule.source_id.clone(),
            assessment,
            mismatches,
            exercised,
        });
    }
    let count = |a: Assessment| {
        u64::try_from(rules.iter().filter(|r| r.assessment == a).count()).unwrap_or(u64::MAX)
    };
    let covered = count(Assessment::Supported);
    let status = if covered == total && reasons.is_empty() {
        Status::Supported
    } else {
        Status::InsufficientCoverage
    };
    let unmatched = decisions
        .as_ref()
        .map(|ds| u64::try_from(ds.len()).unwrap_or(u64::MAX) - matched_events);
    Ok(Report {
        status,
        deployment_id: expected_deployment.to_owned(),
        bundle_sha256: Some(digest),
        reasons,
        preventive: Some(Ratio {
            covered,
            total: preventive_total,
        }),
        observational: Some(Ratio {
            covered: count(Assessment::ObserveOnly),
            total: preventive_total,
        }),
        rules,
        unmatched_events: unmatched,
    })
}
