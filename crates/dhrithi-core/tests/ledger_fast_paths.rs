//! Ledger work package: the one-pass canonicalizer and the bytes entry points agree exactly with
//! the tree reader and serializer of Stage A, on success and on every rejection.

mod common;

use common::*;
use dhrithi_core::json::{self, Limits};
use proptest::prelude::*;

/// Tree path: strict parse, then the serializer (the Stage A result).
fn tree(text: &str) -> Result<String, dhrithi_core::error::Error> {
    json::parse_with(text, Limits::RECORD).map(|v| json::to_string(&v))
}

/// One-pass path.
fn one_pass(text: &str) -> Result<String, dhrithi_core::error::Error> {
    json::canonicalize(text.as_bytes(), Limits::RECORD).map(|b| String::from_utf8(b).unwrap())
}

#[test]
fn one_pass_reproduces_the_fixture_digest() {
    let text = wire_text("contract");
    assert_eq!(
        json::digest_text(text.as_bytes(), Limits::RECORD).unwrap(),
        FIXTURE_DIGEST
    );
}

#[test]
fn one_pass_matches_the_tree_on_hand_picked_inputs() {
    let cases = [
        r#"{"b":1,"a":2}"#,
        r#"{"a":{"z":[1,{"y":null,"x":true}],"c":"q\"\\\n\u0001\u007f/\/"},"A":-0}"#,
        r#"  [ 1 , -9007199254740991 , "x" , [] , {} ]  "#,
        "\"a\u{7f}b\"",
        r#"{"k\"":1,"k":2,"k\\":3}"#,
        r#"{"a":1,"a":1}"#,
        r#"{"a":1,"a":1.5}"#,
        r#"{"a":{"b":1,"b":2}}"#,
        r#"{"rules":[{"limit":1.5}]}"#,
        r#"{"a":"é"}"#,
        r#"{"é":1}"#,
        r#"{"a":"é"}"#,
        r#"{"a":9007199254740992}"#,
        r#"{"a":01}"#,
        r#"{"a":1} x"#,
        r#"{"a" 1}"#,
        r#"{"a":1,}"#,
        r#"{1:1}"#,
        r#"[1,]"#,
        r#"tru"#,
        r#""\x""#,
        r#""\u12""#,
        "\"a\nb\"",
        "",
        "{\"a\":\"b",
    ];
    for c in cases {
        assert_eq!(one_pass(c), tree(c), "input {c:?}");
    }
    let deep = "[".repeat(40);
    assert_eq!(one_pass(&deep), tree(&deep));
    // Many keys, reversed: exercises the set-based duplicate check and the reorder.
    let many: Vec<String> = (0..300).rev().map(|i| format!("\"k{i:03}\":{i}")).collect();
    let text = format!("{{{}}}", many.join(","));
    assert_eq!(one_pass(&text), tree(&text));
    let dup = format!("{{{},\"k007\":1}}", many.join(","));
    assert_eq!(one_pass(&dup), tree(&dup));
    let big = format!("\"{}\"", "a".repeat(Limits::RECORD.max_bytes));
    assert_eq!(one_pass(&big), tree(&big));
}

#[test]
fn invalid_utf8_is_rejected_as_invalid_json() {
    let e = json::canonicalize(b"{\"a\":\"\xff\"}", Limits::RECORD).unwrap_err();
    assert_eq!(e.code, dhrithi_core::error::Code::InvalidJson);
}

fn arb_text() -> impl Strategy<Value = String> {
    // Fragments of JSON, glued at random: mostly well-formed pieces, some broken ones.
    let atom = prop_oneof![
        Just("null".to_owned()),
        Just("true".to_owned()),
        Just("false".to_owned()),
        (-20i64..20).prop_map(|n| n.to_string()),
        Just("9007199254740991".to_owned()),
        Just("9007199254740992".to_owned()),
        Just("1.5".to_owned()),
        Just("1e3".to_owned()),
        Just("01".to_owned()),
        "[a-c\\\\\"/ \u{7f}\u{1}é]{0,4}".prop_map(|s| format!("{s:?}")),
        Just(r#""A\u007f\/\b\f""#.to_owned()),
        Just(r#""é""#.to_owned()),
    ];
    atom.prop_recursive(4, 48, 6, |inner| {
        prop_oneof![
            prop::collection::vec(inner.clone(), 0..5).prop_map(|v| format!("[{}]", v.join(","))),
            prop::collection::vec(("[a-c\"\\\\]{1,2}", inner), 0..6).prop_map(|kv| {
                let members: Vec<String> =
                    kv.into_iter().map(|(k, v)| format!("{k:?}: {v}")).collect();
                format!("{{ {} }}", members.join(" ,"))
            }),
        ]
    })
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(2000))]

    /// The one-pass canonicalizer and the tree reader + serializer give the same bytes, or the
    /// same error (code, path and message), for generated documents.
    #[test]
    fn one_pass_equals_tree_on_generated_documents(text in arb_text()) {
        prop_assert_eq!(one_pass(&text), tree(&text));
    }

    /// Same on arbitrary (mostly invalid) text.
    #[test]
    fn one_pass_equals_tree_on_arbitrary_text(text in "\\PC{0,48}") {
        prop_assert_eq!(one_pass(&text), tree(&text));
    }
}
