//! Wire profile: canonical bytes, digest, strict reader and closed validators.

mod common;

use common::*;
use dhrithi_core::error::Code;
use dhrithi_core::json::{self, Value};
use dhrithi_core::wire::{self, Kind};
use proptest::prelude::*;

#[test]
fn fixture_bundle_digest_is_reproduced_from_the_wire_contract() {
    let bundle = wire("contract");
    assert_eq!(json::content_digest(&bundle).unwrap(), FIXTURE_DIGEST);
    // The receipt and decision carry the same digest.
    for name in ["receipt", "decision"] {
        assert_eq!(
            wire(name).get("bundle_sha256").unwrap().as_str(),
            Some(FIXTURE_DIGEST)
        );
    }
}

#[test]
fn the_three_wire_examples_validate() {
    for (name, kind) in [
        ("contract", Kind::Contract),
        ("receipt", Kind::Receipt),
        ("decision", Kind::Decision),
    ] {
        assert!(wire::validate(&wire(name), kind).is_empty(), "{name}");
        assert_eq!(Kind::infer(&wire(name)), Some(kind));
    }
}

#[test]
fn dhr_wire_ac05_negative_controls_have_stable_codes() {
    // DHR-WIRE-AC05: an unknown major is rejected before anything else, with a reason code.
    for (name, kind) in [
        ("contract", Kind::Contract),
        ("receipt", Kind::Receipt),
        ("decision", Kind::Decision),
    ] {
        let v = wire(name);
        let unexpected = wire::validate(&with(&v, "schema", "unexpected/2".into()), kind);
        assert_eq!(unexpected.len(), 1);
        assert_eq!(unexpected[0].code, Code::UnsupportedMajor);
        let major2 = with(&v, "schema", format!("dhrithi.{name}/2").into());
        // Even with other defects present, only the major is reported.
        let major2 = with(&major2, "extra_key", "x".into());
        let issues = wire::validate(&major2, kind);
        assert_eq!(
            issues.iter().map(|i| i.code).collect::<Vec<_>>(),
            vec![Code::UnsupportedMajor]
        );
        let extra = wire::validate(&with(&v, "extra_key", "unrecognized".into()), kind);
        assert_eq!(extra[0].code, Code::UnknownField);
        assert_eq!(extra[0].path, "$.extra_key");
        let missing = wire::validate(&without(&v, "subject"), kind);
        assert_eq!(missing[0].code, Code::MissingField);
    }
    let d = wire("decision");
    for (bad, code) in [
        ("2026-02-30T00:00:00Z", Code::InvalidTime),
        ("2026-01-01T00:00:00+00:00", Code::InvalidTime),
        ("2026-01-01T00:00:60Z", Code::InvalidTime),
    ] {
        let issues = wire::validate(&with(&d, "time", bad.into()), Kind::Decision);
        assert_eq!(issues[0].code, code, "{bad}");
    }
}

#[test]
fn strict_reader_rejects_each_out_of_profile_input() {
    let cases: [(&str, Code); 9] = [
        (r#"{"a":1,"a":2}"#, Code::DuplicateKey),
        (r#"{"a":0.5}"#, Code::FloatNotAllowed),
        (r#"{"a":3.0}"#, Code::FloatNotAllowed),
        (r#"{"a":1E2}"#, Code::FloatNotAllowed),
        ("{\"a\":\"caf\u{e9}\"}", Code::NonAsciiString),
        (r#"{"a":"☃"}"#, Code::NonAsciiString),
        (r#"{"a":9007199254740992}"#, Code::UnsafeInteger),
        (r#"{"a":Infinity}"#, Code::InvalidJson),
        (r#"{"a":1,}"#, Code::InvalidJson),
    ];
    for (text, code) in cases {
        assert_eq!(json::parse(text).unwrap_err().code, code, "{text}");
    }
}

#[test]
fn decision_action_must_agree_with_its_inclusive_limit() {
    let d = with(&wire("decision"), "action", "admit_before_dispatch".into());
    let issues = wire::validate(&d, Kind::Decision);
    assert_eq!(issues[0].code, Code::ActionContradictsLimit);
}

#[test]
fn duplicate_rule_ids_in_a_bundle_are_rejected() {
    let b = wire("contract");
    let rule = b.get("rules").unwrap().as_array().unwrap()[0].clone();
    let dup = with(&b, "rules", Value::Array(vec![rule.clone(), rule]));
    let issues = wire::validate(&dup, Kind::Contract);
    assert_eq!(issues[0].code, Code::DuplicateRuleId);
}

fn arb_value() -> impl Strategy<Value = Value> {
    let leaf = prop_oneof![
        Just(Value::Null),
        any::<bool>().prop_map(Value::Bool),
        (-json::MAX_SAFE_INTEGER..=json::MAX_SAFE_INTEGER).prop_map(Value::Int),
        "[ -~\\n\\t]{0,12}".prop_map(Value::Str),
    ];
    leaf.prop_recursive(4, 48, 6, |inner| {
        prop_oneof![
            prop::collection::vec(inner.clone(), 0..6).prop_map(Value::Array),
            prop::collection::btree_map("[a-z_]{1,6}", inner, 0..6).prop_map(Value::Object),
        ]
    })
}

proptest! {
    /// Canonicalization is idempotent and the reader round-trips its own output.
    #[test]
    fn canonical_round_trip(v in arb_value()) {
        let c = json::canonical_string(&v).unwrap();
        let back = json::parse_with(&c, json::Limits::BATCH).unwrap();
        prop_assert_eq!(&back, &v);
        prop_assert_eq!(json::canonical_string(&back).unwrap(), c);
    }

    /// Key order in the source text never changes the digest.
    #[test]
    fn digest_is_key_order_invariant(m in prop::collection::btree_map("[a-z]{1,5}", -1000i64..1000, 1..8)) {
        let forward: Vec<String> = m.iter().map(|(k, v)| format!("\"{k}\":{v}")).collect();
        let mut backward = forward.clone();
        backward.reverse();
        let a = json::parse(&format!("{{{}}}", forward.join(","))).unwrap();
        let b = json::parse(&format!("{{ {} }}", backward.join(" , "))).unwrap();
        prop_assert_eq!(json::content_digest(&a).unwrap(), json::content_digest(&b).unwrap());
    }

    /// Arbitrary text never panics the reader.
    #[test]
    fn reader_never_panics(s in "\\PC{0,64}") {
        let _ = json::parse(&s);
    }
}

/// Open question 22, decided in 0.1.2: a report for a record refused for a newer major shows the
/// record's own `schema`; `api::validate` and the lean `batch::check` agree.
#[test]
fn a_report_for_a_newer_major_echoes_the_record_schema() {
    for kind in [Kind::Contract, Kind::Receipt, Kind::Decision] {
        let newer = format!("dhrithi.{}/2", kind.name());
        let text = json::to_string(&with(&wire(kind.name()), "schema", newer.as_str().into()));
        let report = json::parse(&dhrithi_core::api::validate(&text, "")).unwrap();
        let report = report.get("result").unwrap();
        assert_eq!(report.get("schema").unwrap().as_str(), Some(newer.as_str()));
        let checked = dhrithi_core::batch::check(text.as_bytes(), None);
        assert_eq!(checked.schema.as_deref(), Some(newer.as_str()));
        assert_eq!(checked.issues[0].code, Code::UnsupportedMajor);
        let valid =
            dhrithi_core::batch::check(json::to_string(&wire(kind.name())).as_bytes(), None);
        assert_eq!(valid.schema.as_deref(), Some(kind.schema()));
    }
}
