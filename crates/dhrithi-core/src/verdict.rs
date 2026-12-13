//! Hard-gate verdict aggregation (`INT-QUALITY` AC01–AC03).
//!
//! Precedence over the mandatory checks: any `fail` → `fail`; otherwise any `unknown` →
//! `inconclusive`, naming the missing checks; otherwise `pass`. Advisory scores (for example a
//! semantic relevance score) are carried through unchanged and never read: a high score cannot
//! outrank a failed hard rule. Dhrithi provides these semantics for conformance; the release
//! decision belongs to the consumer.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{obj, Value};
use crate::wire::{is_identifier, Fields};
use std::collections::BTreeSet;

/// Result of one mandatory check.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CheckStatus {
    /// The check passed.
    Pass,
    /// The check demonstrably failed.
    Fail,
    /// The evidence for the check is missing or unresolved.
    Unknown,
}

impl CheckStatus {
    fn parse(s: &str) -> Option<Self> {
        match s {
            "pass" => Some(CheckStatus::Pass),
            "fail" => Some(CheckStatus::Fail),
            "unknown" => Some(CheckStatus::Unknown),
            _ => None,
        }
    }
}

/// Aggregate status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    /// Every mandatory check passed.
    Pass,
    /// At least one mandatory check failed.
    Fail,
    /// No check failed, but at least one is unknown.
    Inconclusive,
}

impl Status {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Status::Pass => "pass",
            Status::Fail => "fail",
            Status::Inconclusive => "inconclusive",
        }
    }
}

/// One mandatory check.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Check {
    /// Identifier (`mandatory[i]` when the input gave a bare status).
    pub check_id: String,
    /// Status.
    pub status: CheckStatus,
}

/// The aggregate verdict.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Verdict {
    /// Status.
    pub status: Status,
    /// Failed checks, in input order.
    pub failed: Vec<String>,
    /// Unknown (missing-evidence) checks, in input order.
    pub missing: Vec<String>,
    /// Passed checks, in input order.
    pub passed: Vec<String>,
    /// Advisory entries, unchanged.
    pub advisory: Vec<Value>,
}

impl Verdict {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("status", self.status.as_str().into()),
            ("failed", self.failed.clone().into()),
            ("missing", self.missing.clone().into()),
            ("passed", self.passed.clone().into()),
            (
                "total",
                (self.failed.len() + self.missing.len() + self.passed.len()).into(),
            ),
            ("advisory", Value::Array(self.advisory.clone())),
        ])
    }
}

/// Aggregate validated checks.
pub fn aggregate(checks: &[Check], advisory: Vec<Value>) -> Verdict {
    let pick = |s: CheckStatus| {
        checks
            .iter()
            .filter(|c| c.status == s)
            .map(|c| c.check_id.clone())
            .collect::<Vec<_>>()
    };
    let (failed, missing, passed) = (
        pick(CheckStatus::Fail),
        pick(CheckStatus::Unknown),
        pick(CheckStatus::Pass),
    );
    let status = if !failed.is_empty() {
        Status::Fail
    } else if !missing.is_empty() {
        Status::Inconclusive
    } else {
        Status::Pass
    };
    Verdict {
        status,
        failed,
        missing,
        passed,
        advisory,
    }
}

const CHECK_FIELDS: &[&str] = &["check_id", "status"];
const ADVISORY_FIELDS: &[&str] = &["name", "value"];
const INPUT_FIELDS: &[&str] = &["mandatory", "advisory"];

/// True for an exact non-negative decimal string such as `0.97` or `12`.
fn is_decimal(s: &str) -> bool {
    let mut parts = s.splitn(2, '.');
    let int = parts.next().unwrap_or("");
    let frac = parts.next();
    !int.is_empty()
        && int.len() <= 20
        && int.bytes().all(|c| c.is_ascii_digit())
        && frac
            .is_none_or(|f| !f.is_empty() && f.len() <= 20 && f.bytes().all(|c| c.is_ascii_digit()))
}

/// Validate and aggregate a verdict request:
/// `{"mandatory": ["pass" | {"check_id", "status"}...], "advisory": [{"name", "value": "0.97"}...]}`.
pub fn from_value(input: &Value) -> Result<Verdict> {
    let mut is: Vec<Issue> = Vec::new();
    let Some(f) = Fields::open(input, "$", INPUT_FIELDS, &mut is) else {
        return Err(Error::from_issues("verdict input is not an object", is));
    };
    let items = f.array("mandatory", &mut is).unwrap_or_default();
    let mut checks = Vec::new();
    for (i, item) in items.iter().enumerate() {
        let path = f.item_path("mandatory", i);
        let (id, status) = match item {
            Value::Str(s) => (Some(format!("mandatory[{i}]")), Some(s.as_str())),
            Value::Object(_) => match Fields::open(item, &path, CHECK_FIELDS, &mut is) {
                Some(cf) => (
                    cf.ident("check_id", &mut is).map(str::to_owned),
                    cf.string("status", &mut is),
                ),
                None => (None, None),
            },
            other => {
                is.push(Issue::new(
                    Code::InvalidType,
                    &path,
                    format!(
                        "expected a status string or a check object, found {}",
                        other.type_name()
                    ),
                ));
                (None, None)
            }
        };
        let parsed = status.and_then(|s| {
            let p = CheckStatus::parse(s);
            if p.is_none() {
                is.push(Issue::new(
                    Code::InvalidValue,
                    &path,
                    format!("check status {s:?} is not one of pass, fail, unknown"),
                ));
            }
            p
        });
        if let (Some(check_id), Some(status)) = (id, parsed) {
            checks.push(Check { check_id, status });
        }
    }
    let mut seen = BTreeSet::new();
    for (i, c) in checks.iter().enumerate() {
        if !seen.insert(c.check_id.clone()) {
            is.push(Issue::new(
                Code::DuplicateRuleId,
                format!("$.mandatory[{i}].check_id"),
                format!("check_id {:?} appears more than once", c.check_id),
            ));
        }
    }
    let mut advisory = Vec::new();
    if let Some(a) = input.get("advisory") {
        match a.as_array() {
            Some(list) => {
                for (i, item) in list.iter().enumerate() {
                    let path = format!("$.advisory[{i}]");
                    if let Some(af) = Fields::open(item, &path, ADVISORY_FIELDS, &mut is) {
                        let name = af.string("name", &mut is);
                        if let Some(n) = name {
                            if !is_identifier(n) {
                                is.push(Issue::new(
                                    Code::InvalidIdentifier,
                                    format!("{path}.name"),
                                    "advisory name must be an identifier",
                                ));
                            }
                        }
                        if let Some(v) = af.string("value", &mut is) {
                            if !is_decimal(v) {
                                is.push(Issue::new(
                                    Code::InvalidValue,
                                    format!("{path}.value"),
                                    "advisory value must be an exact decimal string such as \"0.97\"",
                                ));
                            }
                        }
                    }
                    advisory.push(item.clone());
                }
            }
            None => is.push(Issue::new(
                Code::InvalidType,
                "$.advisory",
                "expected an array",
            )),
        }
    }
    if !is.is_empty() {
        return Err(Error::from_issues("verdict input is invalid", is));
    }
    Ok(aggregate(&checks, advisory))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::parse;

    fn status(text: &str) -> &'static str {
        from_value(&parse(text).unwrap()).unwrap().status.as_str()
    }

    #[test]
    fn precedence_follows_the_hard_gate() {
        assert_eq!(
            status(r#"{"mandatory":["pass","unknown"]}"#),
            "inconclusive"
        );
        assert_eq!(status(r#"{"mandatory":["pass","fail","unknown"]}"#), "fail");
        assert_eq!(status(r#"{"mandatory":["pass","pass"]}"#), "pass");
    }

    #[test]
    fn empty_or_unknown_status_is_an_error() {
        let e = from_value(&parse(r#"{"mandatory":[]}"#).unwrap()).unwrap_err();
        assert_eq!(e.code, Code::EmptyArray);
        let e = from_value(&parse(r#"{"mandatory":["maybe"]}"#).unwrap()).unwrap_err();
        assert_eq!(e.code, Code::InvalidValue);
    }

    #[test]
    fn decimal_strings() {
        assert!(is_decimal("0.97"));
        assert!(is_decimal("1"));
        assert!(!is_decimal("1."));
        assert!(!is_decimal(".5"));
        assert!(!is_decimal("-1"));
    }
}
