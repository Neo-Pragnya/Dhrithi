//! The admission boundary of a reserved-attempt ceiling (`DHR-BUDGET`, admission part).
//!
//! Admission is inclusive: `current + increment <= limit_inclusive` admits. A rejected request is
//! a decision in its own right and leaves the used count unchanged.

use crate::error::{Code, Error, Result};
use crate::json::{obj, Value, MAX_SAFE_INTEGER};

/// Outcome of one admission check.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Action {
    /// The reservation fits under the inclusive ceiling.
    AdmitBeforeDispatch,
    /// The reservation would exceed the ceiling; nothing is dispatched.
    RejectBeforeDispatch,
}

impl Action {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Action::AdmitBeforeDispatch => "admit_before_dispatch",
            Action::RejectBeforeDispatch => "reject_before_dispatch",
        }
    }
}

/// The comparison that decides admission. Production uses [`Comparison::AtMost`] only; the strict
/// variant exists so the mutation test can prove the boundary fixtures detect a weakened comparator.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Comparison {
    /// `current + increment <= limit` (the specified, inclusive boundary).
    AtMost,
    /// `current + increment < limit` (a deliberate mutant).
    #[cfg_attr(not(test), allow(dead_code))]
    LessThan,
}

pub(crate) fn admits(current: u64, increment: u64, limit: u64, cmp: Comparison) -> bool {
    // u128: the sum of two safe integers never overflows.
    let projected = u128::from(current) + u128::from(increment);
    match cmp {
        Comparison::AtMost => projected <= u128::from(limit),
        Comparison::LessThan => projected < u128::from(limit),
    }
}

/// The specified action for a request (inputs already validated).
pub fn action_for(current: u64, increment: u64, limit_inclusive: u64) -> Action {
    if admits(current, increment, limit_inclusive, Comparison::AtMost) {
        Action::AdmitBeforeDispatch
    } else {
        Action::RejectBeforeDispatch
    }
}

/// A validated admission decision.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Admission {
    /// The action.
    pub action: Action,
    /// Count before the request.
    pub current: u64,
    /// Requested increment.
    pub increment: u64,
    /// Inclusive ceiling.
    pub limit_inclusive: u64,
    /// Count after the decision: `current + increment` when admitted, `current` when rejected.
    pub used_after: u64,
}

impl Admission {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("action", self.action.as_str().into()),
            (
                "admitted",
                (self.action == Action::AdmitBeforeDispatch).into(),
            ),
            ("current", self.current.into()),
            ("increment", self.increment.into()),
            ("limit_inclusive", self.limit_inclusive.into()),
            ("used_after", self.used_after.into()),
        ])
    }
}

fn check(name: &str, v: i64, min: i64) -> Result<u64> {
    if (min..=MAX_SAFE_INTEGER).contains(&v) {
        Ok(u64::try_from(v).unwrap_or(0))
    } else {
        Err(Error::at(
            Code::OutOfRange,
            format!("$.{name}"),
            format!("{name} {v} is outside [{min}, {MAX_SAFE_INTEGER}]"),
        ))
    }
}

/// Evaluate admission. `current >= 0`, `increment >= 1`, `limit_inclusive >= 0`, all safe integers.
pub fn evaluate(current: i64, increment: i64, limit_inclusive: i64) -> Result<Admission> {
    let c = check("current", current, 0)?;
    let n = check("increment", increment, 1)?;
    let l = check("limit_inclusive", limit_inclusive, 0)?;
    let action = action_for(c, n, l);
    let used_after = if action == Action::AdmitBeforeDispatch {
        c + n
    } else {
        c
    };
    Ok(Admission {
        action,
        current: c,
        increment: n,
        limit_inclusive: l,
        used_after,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The decision vectors D01 and D02 as (current, increment, limit, expected action).
    const BOUNDARY_FIXTURES: [(u64, u64, u64, Action); 2] = [
        (2, 1, 3, Action::AdmitBeforeDispatch),
        (3, 1, 3, Action::RejectBeforeDispatch),
    ];

    fn fixtures_pass(cmp: Comparison) -> bool {
        BOUNDARY_FIXTURES.iter().all(|&(c, n, l, want)| {
            let got = if admits(c, n, l, cmp) {
                Action::AdmitBeforeDispatch
            } else {
                Action::RejectBeforeDispatch
            };
            got == want
        })
    }

    #[test]
    fn int_quality_ac03_strict_mutant_fails_the_third_attempt_fixture() {
        // INT-QUALITY-AC03: the specified comparator passes the boundary fixtures...
        assert!(fixtures_pass(Comparison::AtMost));
        // ...and substituting a strict comparison makes the third-of-three fixture (D01) fail.
        assert!(!fixtures_pass(Comparison::LessThan));
        assert!(!admits(2, 1, 3, Comparison::LessThan));
    }

    #[test]
    fn rejection_does_not_increment() {
        let a = evaluate(3, 1, 3).unwrap();
        assert_eq!(a.action, Action::RejectBeforeDispatch);
        assert_eq!(a.used_after, 3);
        let a = evaluate(2, 1, 3).unwrap();
        assert_eq!(a.used_after, 3);
    }

    #[test]
    fn out_of_range_inputs_are_errors() {
        assert_eq!(evaluate(-1, 1, 3).unwrap_err().code, Code::OutOfRange);
        assert_eq!(evaluate(0, 0, 3).unwrap_err().code, Code::OutOfRange);
        assert_eq!(
            evaluate(0, 1, MAX_SAFE_INTEGER + 1).unwrap_err().code,
            Code::OutOfRange
        );
        let a = evaluate(MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER).unwrap();
        assert_eq!(a.action, Action::RejectBeforeDispatch);
    }
}
