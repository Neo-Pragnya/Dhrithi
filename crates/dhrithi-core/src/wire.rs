//! Closed validators for the three v1 records: `dhrithi.contract/1`, `dhrithi.receipt/1` and
//! `dhrithi.decision/1`.
//!
//! The `schema` field is checked before anything else: an unsupported major stops validation
//! with a single `unsupported_major` issue. Otherwise every issue in the record is collected,
//! in field order, each with its JSON path.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{Value, MAX_SAFE_INTEGER};
use std::collections::{BTreeMap, BTreeSet};

/// Schema identifier of the contract bundle.
pub const CONTRACT_SCHEMA: &str = "dhrithi.contract/1";
/// Schema identifier of the capability receipt.
pub const RECEIPT_SCHEMA: &str = "dhrithi.receipt/1";
/// Schema identifier of the decision event.
pub const DECISION_SCHEMA: &str = "dhrithi.decision/1";

/// Admission actions of a decision event.
pub const ACTIONS: [&str; 2] = ["admit_before_dispatch", "reject_before_dispatch"];
/// Scopes a receipt may claim.
pub const RECEIPT_SCOPES: [&str; 2] = ["root_run", "worker"];
/// Units a receipt may claim.
pub const RECEIPT_UNITS: [&str; 2] = ["reserved_attempts", "completed_calls"];
/// Enforcement points a receipt may claim.
pub const RECEIPT_POINTS: [&str; 3] = ["before_dispatch", "after_dispatch", "after_export"];
/// Modes a receipt may claim.
pub const RECEIPT_MODES: [&str; 3] = ["enforce", "observe", "unsupported"];

/// The three v1 record kinds.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// `dhrithi.contract/1`
    Contract,
    /// `dhrithi.receipt/1`
    Receipt,
    /// `dhrithi.decision/1`
    Decision,
}

impl Kind {
    /// The schema identifier this reader supports for the kind.
    pub fn schema(self) -> &'static str {
        match self {
            Kind::Contract => CONTRACT_SCHEMA,
            Kind::Receipt => RECEIPT_SCHEMA,
            Kind::Decision => DECISION_SCHEMA,
        }
    }
    /// Short name (`contract`, `receipt`, `decision`).
    pub fn name(self) -> &'static str {
        match self {
            Kind::Contract => "contract",
            Kind::Receipt => "receipt",
            Kind::Decision => "decision",
        }
    }
    /// Parse a short name.
    pub fn from_name(name: &str) -> Option<Kind> {
        match name {
            "contract" => Some(Kind::Contract),
            "receipt" => Some(Kind::Receipt),
            "decision" => Some(Kind::Decision),
            _ => None,
        }
    }
    /// Infer the kind from a `schema` value's family (`dhrithi.<kind>/<major>`), whatever the major.
    pub fn infer(record: &Value) -> Option<Kind> {
        let schema = record.get("schema")?.as_str()?;
        let family = schema.strip_prefix("dhrithi.")?.split('/').next()?;
        Kind::from_name(family)
    }
}

/// True when `s` matches `^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$`.
pub fn is_identifier(s: &str) -> bool {
    let b = s.as_bytes();
    !b.is_empty()
        && b.len() <= 128
        && b[0].is_ascii_alphanumeric()
        && b[1..]
            .iter()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'@' | b'.' | b'_' | b'/' | b'-'))
}

/// True when `s` is 64 lowercase hexadecimal characters.
pub fn is_digest(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f'))
}

/// True when `s` is a calendar-valid UTC instant `YYYY-MM-DDTHH:MM:SSZ` (year 1–9999, seconds 00–59).
pub fn valid_wire_time(s: &str) -> bool {
    let b = s.as_bytes();
    if b.len() != 20 {
        return false;
    }
    let digit_at = [0, 1, 2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18];
    if !digit_at.iter().all(|&i| b[i].is_ascii_digit())
        || b[4] != b'-'
        || b[7] != b'-'
        || b[10] != b'T'
        || b[13] != b':'
        || b[16] != b':'
        || b[19] != b'Z'
    {
        return false;
    }
    let num = |from: usize, to: usize| -> u32 {
        b[from..to]
            .iter()
            .fold(0u32, |acc, c| acc * 10 + u32::from(c - b'0'))
    };
    let (year, month, day) = (num(0, 4), num(5, 7), num(8, 10));
    let (hour, minute, second) = (num(11, 13), num(14, 16), num(17, 19));
    if year == 0 || !(1..=12).contains(&month) || hour > 23 || minute > 59 || second > 59 {
        return false;
    }
    let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
    let days = match month {
        2 if leap => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    };
    (1..=days).contains(&day)
}

/// Collects issues while walking one closed object.
pub(crate) struct Fields<'a> {
    map: &'a BTreeMap<String, Value>,
    path: String,
    allowed: &'static [&'static str],
}

impl<'a> Fields<'a> {
    /// Start on `v` at `path`; a non-object pushes `not_an_object` and returns None.
    pub(crate) fn open(
        v: &'a Value,
        path: &str,
        allowed: &'static [&'static str],
        issues: &mut Vec<Issue>,
    ) -> Option<Self> {
        match v.as_object() {
            Some(map) => {
                for key in map.keys() {
                    if !allowed.contains(&key.as_str()) {
                        issues.push(Issue::new(
                            Code::UnknownField,
                            format!("{path}.{key}"),
                            format!("field {key:?} is not part of the closed schema"),
                        ));
                    }
                }
                Some(Fields {
                    map,
                    path: path.to_owned(),
                    allowed,
                })
            }
            None => {
                issues.push(Issue::new(
                    Code::NotAnObject,
                    path,
                    format!("expected an object, found {}", v.type_name()),
                ));
                None
            }
        }
    }

    fn at(&self, key: &str) -> String {
        format!("{}.{key}", self.path)
    }

    /// The value of a required field (pushes `missing_field` when absent).
    pub(crate) fn required(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a Value> {
        debug_assert!(self.allowed.contains(&key));
        let v = self.map.get(key);
        if v.is_none() {
            issues.push(Issue::new(
                Code::MissingField,
                self.at(key),
                format!("required field {key:?} is missing"),
            ));
        }
        v
    }

    /// A required string.
    pub(crate) fn string(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a str> {
        let v = self.required(key, issues)?;
        match v.as_str() {
            Some(s) => Some(s),
            None => {
                issues.push(Issue::new(
                    Code::InvalidType,
                    self.at(key),
                    format!("expected a string, found {}", v.type_name()),
                ));
                None
            }
        }
    }

    /// A required identifier.
    pub(crate) fn ident(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.string(key, issues)?;
        if is_identifier(s) {
            Some(s)
        } else {
            issues.push(Issue::new(
                Code::InvalidIdentifier,
                self.at(key),
                "identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$",
            ));
            None
        }
    }

    /// A required lowercase SHA-256 hex digest.
    pub(crate) fn digest(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.string(key, issues)?;
        if is_digest(s) {
            Some(s)
        } else {
            issues.push(Issue::new(
                Code::InvalidDigest,
                self.at(key),
                "digest must be 64 lowercase hexadecimal characters",
            ));
            None
        }
    }

    /// A required string from a fixed set.
    pub(crate) fn one_of(
        &self,
        key: &str,
        allowed: &[&'static str],
        issues: &mut Vec<Issue>,
    ) -> Option<&'static str> {
        let s = self.string(key, issues)?;
        match allowed.iter().find(|a| **a == s) {
            Some(a) => Some(a),
            None => {
                issues.push(Issue::new(
                    Code::InvalidValue,
                    self.at(key),
                    format!("{s:?} is not one of {allowed:?}"),
                ));
                None
            }
        }
    }

    /// A required integer in `[min, MAX_SAFE_INTEGER]`.
    pub(crate) fn int(&self, key: &str, min: i64, issues: &mut Vec<Issue>) -> Option<u64> {
        let v = self.required(key, issues)?;
        match v.as_int() {
            Some(n) if (min..=MAX_SAFE_INTEGER).contains(&n) => u64::try_from(n).ok(),
            Some(n) => {
                issues.push(Issue::new(
                    Code::OutOfRange,
                    self.at(key),
                    format!("{n} is outside [{min}, {MAX_SAFE_INTEGER}]"),
                ));
                None
            }
            None => {
                issues.push(Issue::new(
                    Code::InvalidType,
                    self.at(key),
                    format!("expected an integer, found {}", v.type_name()),
                ));
                None
            }
        }
    }

    /// A required UTC wire time.
    pub(crate) fn time(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.string(key, issues)?;
        if valid_wire_time(s) {
            Some(s)
        } else {
            issues.push(Issue::new(
                Code::InvalidTime,
                self.at(key),
                "time must be a calendar-valid UTC instant YYYY-MM-DDTHH:MM:SSZ",
            ));
            None
        }
    }

    /// A required non-empty array.
    pub(crate) fn array(&self, key: &str, issues: &mut Vec<Issue>) -> Option<&'a [Value]> {
        let v = self.required(key, issues)?;
        match v.as_array() {
            Some([]) => {
                issues.push(Issue::new(
                    Code::EmptyArray,
                    self.at(key),
                    "at least one item is required",
                ));
                None
            }
            Some(a) => Some(a),
            None => {
                issues.push(Issue::new(
                    Code::InvalidType,
                    self.at(key),
                    format!("expected an array, found {}", v.type_name()),
                ));
                None
            }
        }
    }

    /// Path of an array item.
    pub(crate) fn item_path(&self, key: &str, i: usize) -> String {
        format!("{}.{key}[{i}]", self.path)
    }
}

/// Check the `schema` field: `None` when it equals `expected`, else the `unsupported_major` issue.
pub fn check_major(record: &Value, expected: &str, path: &str) -> Option<Issue> {
    let found = record.get("schema");
    if found.and_then(Value::as_str) == Some(expected) {
        return None;
    }
    let what = match found {
        None if record.as_object().is_none() => format!("record is {}", record.type_name()),
        None => "schema field is missing".to_owned(),
        Some(Value::Str(s)) => format!("schema {s:?}"),
        Some(v) => format!("schema is {}", v.type_name()),
    };
    Some(Issue::new(
        Code::UnsupportedMajor,
        format!("{path}.schema"),
        format!("{what}; this reader supports {expected:?} only"),
    ))
}

/// The `schema` a validation report shows for a record validated as `kind`.
///
/// When the record is refused because of its `schema` value (an `unsupported_major` issue at
/// `$.schema`, for example a newer major such as `dhrithi.contract/2`) and that value is a string,
/// the report echoes the record's own value; the supported version stays in the issue's message.
/// Otherwise (a valid record, other issues, a missing or non-string `schema`, or a record that did
/// not parse) it is the schema of `kind`. No kind gives no schema.
pub fn report_schema(
    record: Option<&Value>,
    kind: Option<Kind>,
    issues: &[Issue],
) -> Option<std::borrow::Cow<'static, str>> {
    let kind = kind?;
    let refused_for_schema = issues
        .iter()
        .any(|i| i.code == Code::UnsupportedMajor && i.path == "$.schema");
    let own = record
        .filter(|_| refused_for_schema)
        .and_then(|r| r.get("schema"))
        .and_then(Value::as_str);
    Some(match own {
        Some(s) => std::borrow::Cow::Owned(s.to_owned()),
        None => std::borrow::Cow::Borrowed(kind.schema()),
    })
}

/// A rule of a validated contract.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Rule {
    /// Rule identifier, unique within the bundle.
    pub rule_id: String,
    /// The source requirement and revision the rule was compiled from.
    pub source_id: String,
    /// The governed operation.
    pub operation: String,
    /// Accounting scope (`root_run` in v1).
    pub scope: String,
    /// Measured quantity (`reserved_attempts` in v1).
    pub unit: String,
    /// Where the rule must take effect (`before_dispatch` in v1).
    pub enforcement_point: String,
    /// Required mode (`enforce` in v1).
    pub required_mode: String,
    /// Inclusive ceiling.
    pub limit_inclusive: u64,
}

/// A validated `dhrithi.contract/1` bundle.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Contract {
    /// Governed subject.
    pub subject: String,
    /// Release identity.
    pub release_id: String,
    /// Rules in bundle order.
    pub rules: Vec<Rule>,
}

/// One per-rule claim of a receipt.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Claim {
    /// Rule the claim is about.
    pub rule_id: String,
    /// Claimed operation.
    pub operation: String,
    /// Claimed scope.
    pub scope: String,
    /// Claimed unit.
    pub unit: String,
    /// Claimed enforcement point.
    pub enforcement_point: String,
    /// Claimed effective mode.
    pub mode: String,
}

/// A validated `dhrithi.receipt/1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Receipt {
    /// Runtime producer.
    pub producer: String,
    /// Deployment that loaded the bundle.
    pub deployment_id: String,
    /// Subject.
    pub subject: String,
    /// Release.
    pub release_id: String,
    /// Digest of the bundle the runtime loaded.
    pub bundle_sha256: String,
    /// Per-rule claims.
    pub coverage: Vec<Claim>,
}

/// A validated `dhrithi.decision/1`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Decision {
    /// Producer; with `event_id` the redelivery key.
    pub producer: String,
    /// Deployment.
    pub deployment_id: String,
    /// Subject.
    pub subject: String,
    /// Release.
    pub release_id: String,
    /// Bundle digest.
    pub bundle_sha256: String,
    /// Producer-scoped event identifier.
    pub event_id: String,
    /// Root run.
    pub run_id: String,
    /// Trace.
    pub trace_id: String,
    /// Rule decided.
    pub rule_id: String,
    /// Event time (UTC whole seconds).
    pub time: String,
    /// Action identifier.
    pub action_id: String,
    /// Operation.
    pub operation: String,
    /// Scope.
    pub scope: String,
    /// Unit.
    pub unit: String,
    /// Enforcement point.
    pub enforcement_point: String,
    /// Count before the request.
    pub current: u64,
    /// Requested increment.
    pub requested_increment: u64,
    /// Inclusive limit.
    pub limit_inclusive: u64,
    /// Admission action.
    pub action: String,
}

const CONTRACT_FIELDS: &[&str] = &["schema", "subject", "release_id", "rules"];
const RULE_FIELDS: &[&str] = &[
    "rule_id",
    "source_id",
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "required_mode",
    "limit_inclusive",
];
const RECEIPT_FIELDS: &[&str] = &[
    "schema",
    "producer",
    "deployment_id",
    "subject",
    "release_id",
    "bundle_sha256",
    "coverage",
];
const CLAIM_FIELDS: &[&str] = &[
    "rule_id",
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "mode",
];
const DECISION_FIELDS: &[&str] = &[
    "schema",
    "producer",
    "deployment_id",
    "subject",
    "release_id",
    "bundle_sha256",
    "event_id",
    "run_id",
    "trace_id",
    "rule_id",
    "time",
    "action_id",
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "current",
    "requested_increment",
    "limit_inclusive",
    "action",
];

fn check_unique_ids<'a>(
    ids: impl Iterator<Item = (usize, &'a str)>,
    path: &str,
    key: &str,
    issues: &mut Vec<Issue>,
) {
    let mut seen = BTreeSet::new();
    for (i, id) in ids {
        if !seen.insert(id) {
            issues.push(Issue::new(
                Code::DuplicateRuleId,
                format!("{path}.{key}[{i}].rule_id"),
                format!("rule_id {id:?} appears more than once"),
            ));
        }
    }
}

fn finish<T>(kind: Kind, value: Option<T>, issues: Vec<Issue>) -> Result<T> {
    match value {
        Some(v) if issues.is_empty() => Ok(v),
        _ => Err(Error::from_issues(
            format!("{} is not a valid {}", kind.name(), kind.schema()),
            issues,
        )),
    }
}

/// Validate a contract bundle at `path` (use `"$"` for a document root).
pub fn contract(v: &Value, path: &str) -> Result<Contract> {
    if let Some(issue) = check_major(v, CONTRACT_SCHEMA, path) {
        return Err(Error::from_issues(
            "unsupported contract schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, path, CONTRACT_FIELDS, &mut is)?;
        let subject = f.ident("subject", &mut is);
        let release_id = f.ident("release_id", &mut is);
        let items = f.array("rules", &mut is);
        let mut rules = Vec::new();
        let mut ok = true;
        for (i, item) in items.unwrap_or_default().iter().enumerate() {
            let p = f.item_path("rules", i);
            match rule(item, &p, &mut is) {
                Some(r) => rules.push(r),
                None => ok = false,
            }
        }
        check_unique_ids(
            rules.iter().map(|r| r.rule_id.as_str()).enumerate(),
            path,
            "rules",
            &mut is,
        );
        let (subject, release_id) = (subject?, release_id?);
        items?;
        ok.then(|| Contract {
            subject: subject.to_owned(),
            release_id: release_id.to_owned(),
            rules,
        })
    })();
    finish(Kind::Contract, out, is)
}

fn rule(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<Rule> {
    let f = Fields::open(v, path, RULE_FIELDS, is)?;
    let rule_id = f.ident("rule_id", is);
    let source_id = f.ident("source_id", is);
    let operation = f.ident("operation", is);
    let scope = f.one_of("scope", &["root_run"], is);
    let unit = f.one_of("unit", &["reserved_attempts"], is);
    let point = f.one_of("enforcement_point", &["before_dispatch"], is);
    let mode = f.one_of("required_mode", &["enforce"], is);
    let limit = f.int("limit_inclusive", 0, is);
    Some(Rule {
        rule_id: rule_id?.to_owned(),
        source_id: source_id?.to_owned(),
        operation: operation?.to_owned(),
        scope: scope?.to_owned(),
        unit: unit?.to_owned(),
        enforcement_point: point?.to_owned(),
        required_mode: mode?.to_owned(),
        limit_inclusive: limit?,
    })
}

/// Validate a capability receipt.
pub fn receipt(v: &Value, path: &str) -> Result<Receipt> {
    if let Some(issue) = check_major(v, RECEIPT_SCHEMA, path) {
        return Err(Error::from_issues(
            "unsupported receipt schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, path, RECEIPT_FIELDS, &mut is)?;
        let producer = f.ident("producer", &mut is);
        let deployment_id = f.ident("deployment_id", &mut is);
        let subject = f.ident("subject", &mut is);
        let release_id = f.ident("release_id", &mut is);
        let digest = f.digest("bundle_sha256", &mut is);
        let items = f.array("coverage", &mut is);
        let mut claims = Vec::new();
        let mut ok = true;
        for (i, item) in items.unwrap_or_default().iter().enumerate() {
            let p = f.item_path("coverage", i);
            match claim(item, &p, &mut is) {
                Some(c) => claims.push(c),
                None => ok = false,
            }
        }
        check_unique_ids(
            claims.iter().map(|c| c.rule_id.as_str()).enumerate(),
            path,
            "coverage",
            &mut is,
        );
        let out = Receipt {
            producer: producer?.to_owned(),
            deployment_id: deployment_id?.to_owned(),
            subject: subject?.to_owned(),
            release_id: release_id?.to_owned(),
            bundle_sha256: digest?.to_owned(),
            coverage: claims,
        };
        items?;
        ok.then_some(out)
    })();
    finish(Kind::Receipt, out, is)
}

fn claim(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<Claim> {
    let f = Fields::open(v, path, CLAIM_FIELDS, is)?;
    let rule_id = f.ident("rule_id", is);
    let operation = f.ident("operation", is);
    let scope = f.one_of("scope", &RECEIPT_SCOPES, is);
    let unit = f.one_of("unit", &RECEIPT_UNITS, is);
    let point = f.one_of("enforcement_point", &RECEIPT_POINTS, is);
    let mode = f.one_of("mode", &RECEIPT_MODES, is);
    Some(Claim {
        rule_id: rule_id?.to_owned(),
        operation: operation?.to_owned(),
        scope: scope?.to_owned(),
        unit: unit?.to_owned(),
        enforcement_point: point?.to_owned(),
        mode: mode?.to_owned(),
    })
}

/// Validate a decision event, including that its action agrees with its own inclusive limit.
pub fn decision(v: &Value, path: &str) -> Result<Decision> {
    if let Some(issue) = check_major(v, DECISION_SCHEMA, path) {
        return Err(Error::from_issues(
            "unsupported decision schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, path, DECISION_FIELDS, &mut is)?;
        let s = |k: &str, is: &mut Vec<Issue>| f.ident(k, is).map(str::to_owned);
        let producer = s("producer", &mut is);
        let deployment_id = s("deployment_id", &mut is);
        let subject = s("subject", &mut is);
        let release_id = s("release_id", &mut is);
        let digest = f.digest("bundle_sha256", &mut is).map(str::to_owned);
        let event_id = s("event_id", &mut is);
        let run_id = s("run_id", &mut is);
        let trace_id = s("trace_id", &mut is);
        let rule_id = s("rule_id", &mut is);
        let time = f.time("time", &mut is).map(str::to_owned);
        let action_id = s("action_id", &mut is);
        let operation = s("operation", &mut is);
        let scope = f.one_of("scope", &["root_run"], &mut is);
        let unit = f.one_of("unit", &["reserved_attempts"], &mut is);
        let point = f.one_of("enforcement_point", &["before_dispatch"], &mut is);
        let current = f.int("current", 0, &mut is);
        let increment = f.int("requested_increment", 1, &mut is);
        let limit = f.int("limit_inclusive", 0, &mut is);
        let action = f.one_of("action", &ACTIONS, &mut is);
        if let (Some(c), Some(n), Some(l), Some(a)) = (current, increment, limit, action) {
            let expected = crate::admission::action_for(c, n, l);
            if expected.as_str() != a {
                is.push(Issue::new(
                    Code::ActionContradictsLimit,
                    format!("{path}.action"),
                    format!(
                        "current {c} + increment {n} against inclusive limit {l} gives {}, not {a}",
                        expected.as_str()
                    ),
                ));
            }
        }
        Some(Decision {
            producer: producer?,
            deployment_id: deployment_id?,
            subject: subject?,
            release_id: release_id?,
            bundle_sha256: digest?,
            event_id: event_id?,
            run_id: run_id?,
            trace_id: trace_id?,
            rule_id: rule_id?,
            time: time?,
            action_id: action_id?,
            operation: operation?,
            scope: scope?.to_owned(),
            unit: unit?.to_owned(),
            enforcement_point: point?.to_owned(),
            current: current?,
            requested_increment: increment?,
            limit_inclusive: limit?,
            action: action?.to_owned(),
        })
    })();
    finish(Kind::Decision, out, is)
}

/// Validate a record of the given kind; returns the issues (empty when valid).
pub fn validate(v: &Value, kind: Kind) -> Vec<Issue> {
    let r = match kind {
        Kind::Contract => contract(v, "$").map(|_| ()),
        Kind::Receipt => receipt(v, "$").map(|_| ()),
        Kind::Decision => decision(v, "$").map(|_| ()),
    };
    r.err().map(|e| e.issues).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wire_time_matches_the_reference_rules() {
        assert!(valid_wire_time("2026-01-01T00:00:09Z"));
        assert!(valid_wire_time("2024-02-29T23:59:59Z"));
        assert!(!valid_wire_time("2026-02-29T00:00:00Z"));
        assert!(!valid_wire_time("2026-02-30T00:00:00Z"));
        assert!(!valid_wire_time("1900-02-29T00:00:00Z"));
        assert!(valid_wire_time("2000-02-29T00:00:00Z"));
        assert!(!valid_wire_time("2026-01-01T00:00:00+00:00"));
        assert!(!valid_wire_time("2026-01-01T00:00:60Z"));
        assert!(!valid_wire_time("2026-01-01T24:00:00Z"));
        assert!(!valid_wire_time("0000-01-01T00:00:00Z"));
        assert!(!valid_wire_time("2026-01-01T00:00:00.5Z"));
        assert!(!valid_wire_time("2026-01-01 00:00:00Z"));
        assert!(!valid_wire_time("2026-13-01T00:00:00Z"));
        assert!(!valid_wire_time("2026-04-31T00:00:00Z"));
    }

    #[test]
    fn identifiers_follow_the_schema_pattern() {
        assert!(is_identifier("GUIDE-17@r7"));
        assert!(is_identifier(&"a".repeat(128)));
        assert!(!is_identifier(&"a".repeat(129)));
        assert!(!is_identifier("-x"));
        assert!(!is_identifier(""));
        assert!(!is_identifier("a b"));
    }
}
