//! The contract compiler and the compile-to-target capability matrix.

mod common;

use common::*;
use dhrithi_core::compile::{compatibility, compile};
use dhrithi_core::error::Code;
use dhrithi_core::json::{self, Value};
use proptest::prelude::*;

const FIXTURE_REQUIREMENTS: &str = r#"{
  "subject": "guide-agent",
  "sources": [{"id": "GUIDE-17", "revision": "r7"}],
  "obligations": [{"rule_id": "retrieval-attempt-ceiling", "source": "GUIDE-17", "operation": "retrieve",
    "scope": "root_run", "unit": "reserved_attempts", "enforcement_point": "before_dispatch",
    "mode": "enforce", "bound": {"comparison": "<=", "limit": 3}}]
}"#;

fn release() -> Value {
    json::parse(r#"{"release_id":"guide-r7"}"#).unwrap()
}

fn reqs() -> Value {
    json::parse(FIXTURE_REQUIREMENTS).unwrap()
}

fn obligation(over: &[(&str, Value)]) -> Value {
    let mut o = reqs().get("obligations").unwrap().as_array().unwrap()[0].clone();
    for (k, v) in over {
        o = with(&o, k, v.clone());
    }
    o
}

fn with_obligations(list: Vec<Value>) -> Value {
    with(&reqs(), "obligations", Value::Array(list))
}

#[test]
fn compiling_the_fixture_requirement_reproduces_the_wire_bundle() {
    let c = compile(&reqs(), &release()).unwrap();
    assert_eq!(c.bundle, wire("contract"));
    assert_eq!(c.bundle_sha256, FIXTURE_DIGEST);
}

#[test]
fn exclusive_bound_resolves_to_the_inclusive_ceiling() {
    let r = with_obligations(vec![obligation(&[(
        "bound",
        json::parse(r#"{"comparison":"<","limit":4}"#).unwrap(),
    )])]);
    let c = compile(&r, &release()).unwrap();
    assert_eq!(c.bundle_sha256, FIXTURE_DIGEST);
}

#[test]
fn dhr_compile_ac03_duplicate_rule_ids_rejected_before_canonicalization() {
    // DHR-COMPILE-AC03: the duplicate is reported even when the obligations have other defects,
    // because it is checked before any rule is projected.
    let bad_unit = obligation(&[("unit", "completed_calls".into())]);
    let r = with_obligations(vec![obligation(&[]), bad_unit]);
    let e = compile(&r, &release()).unwrap_err();
    assert_eq!(e.code, Code::DuplicateRuleId);
    assert!(e.issues.iter().all(|i| i.code == Code::DuplicateRuleId));
}

#[test]
fn ambiguities_that_change_the_decision_fail_compilation() {
    let cases: Vec<(Value, Code)> = vec![
        (
            obligation(&[("bound", json::parse(r#"{"limit":3}"#).unwrap())]),
            Code::AmbiguousBoundary,
        ),
        (
            obligation(&[(
                "bound",
                json::parse(r#"{"comparison":">=","limit":3}"#).unwrap(),
            )]),
            Code::UnsupportedComparison,
        ),
        (
            obligation(&[(
                "bound",
                json::parse(r#"{"comparison":"<","limit":0}"#).unwrap(),
            )]),
            Code::UnsatisfiableBound,
        ),
        (
            obligation(&[("source", "GUIDE-99".into())]),
            Code::UnresolvedSource,
        ),
        (
            obligation(&[("source", "GUIDE-17@r6".into())]),
            Code::UnresolvedSource,
        ),
        (
            obligation(&[("unit", "completed_calls".into())]),
            Code::UnsupportedUnit,
        ),
        (
            obligation(&[("scope", "worker".into())]),
            Code::UnsupportedScope,
        ),
        (
            obligation(&[("enforcement_point", "after_export".into())]),
            Code::UnsupportedEnforcementPoint,
        ),
        (
            obligation(&[("mode", "observe".into())]),
            Code::UnsupportedMode,
        ),
    ];
    for (o, code) in cases {
        let e = compile(&with_obligations(vec![o]), &release()).unwrap_err();
        assert_eq!(e.code, code, "{:?}", e.issues);
    }
    let twice =
        json::parse(r#"[{"id":"GUIDE-17","revision":"r7"},{"id":"GUIDE-17","revision":"r6"}]"#)
            .unwrap();
    let e = compile(&with(&reqs(), "sources", twice), &release()).unwrap_err();
    assert_eq!(e.code, Code::AmbiguousSource);
}

#[test]
fn pinned_source_revision_is_accepted() {
    let r = with_obligations(vec![obligation(&[("source", "GUIDE-17@r7".into())])]);
    assert_eq!(
        compile(&r, &release()).unwrap().bundle_sha256,
        FIXTURE_DIGEST
    );
}

proptest! {
    /// The bundle does not depend on obligation order.
    #[test]
    fn compilation_is_permutation_invariant(n in 1usize..6, seed in any::<u64>()) {
        let list: Vec<Value> = (0..n)
            .map(|i| obligation(&[("rule_id", format!("rule-{i}").into()), ("bound",
                json::parse(&format!(r#"{{"comparison":"<=","limit":{i}}}"#)).unwrap())]))
            .collect();
        let mut shuffled = list.clone();
        let len = shuffled.len();
        shuffled.rotate_left(usize::try_from(seed % len as u64).unwrap());
        shuffled.reverse();
        let a = compile(&with_obligations(list), &release()).unwrap();
        let b = compile(&with_obligations(shuffled), &release()).unwrap();
        prop_assert_eq!(a.canonical, b.canonical);
    }
}

fn target(caps: &str) -> Value {
    json::parse(&format!(
        r#"{{"target_id":"mock-runtime","version":"1.0.0","capabilities":{caps}}}"#
    ))
    .unwrap()
}

#[test]
fn dhr_compile_ac02_completed_calls_target_is_unsupported_naming_the_unit() {
    // DHR-COMPILE-AC02: a target that counts completed responses cannot enforce a rule over
    // reserved attempts; the matrix names the mismatched unit.
    let t = target(
        r#"[{"operation":"retrieve","scope":"root_run","unit":"completed_calls","enforcement_point":"before_dispatch","modes":["enforce","observe"]}]"#,
    );
    let r = compatibility(&wire("contract"), &t).unwrap();
    let row = &r.get("rules").unwrap().as_array().unwrap()[0];
    assert_eq!(row.get("outcome").unwrap().as_str(), Some("unsupported"));
    let m = &row.get("mismatches").unwrap().as_array().unwrap()[0];
    assert_eq!(m.get("field").unwrap().as_str(), Some("unit"));
    assert_eq!(
        m.get("required").unwrap().as_str(),
        Some("reserved_attempts")
    );
    assert_eq!(m.get("offered").unwrap().as_str(), Some("completed_calls"));
    assert_eq!(r.get("compatible"), Some(&Value::Bool(false)));
}

#[test]
fn matrix_separates_preventive_and_observation_only_targets() {
    let exact = target(
        r#"[{"operation":"retrieve","scope":"root_run","unit":"reserved_attempts","enforcement_point":"before_dispatch","modes":["enforce"]}]"#,
    );
    let r = compatibility(&wire("contract"), &exact).unwrap();
    assert_eq!(r.get("compatible"), Some(&Value::Bool(true)));
    let after = target(
        r#"[{"operation":"retrieve","scope":"root_run","unit":"reserved_attempts","enforcement_point":"after_export","modes":["observe"]}]"#,
    );
    let r = compatibility(&wire("contract"), &after).unwrap();
    let row = &r.get("rules").unwrap().as_array().unwrap()[0];
    assert_eq!(
        row.get("outcome").unwrap().as_str(),
        Some("observation_only")
    );
    let none = target("[]".trim());
    let e = compatibility(&wire("contract"), &none).unwrap_err();
    assert_eq!(e.code, Code::EmptyArray);
}
