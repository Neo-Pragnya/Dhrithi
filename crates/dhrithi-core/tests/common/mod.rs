//! Shared fixture loading for the integration tests.
#![allow(dead_code)]

use dhrithi_core::json::{self, Limits, Value};
use std::path::PathBuf;

/// Repository root (two levels above this crate).
pub fn repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// Raw text of a vendored wire example (`contract`, `receipt`, `decision`).
pub fn wire_text(name: &str) -> String {
    std::fs::read_to_string(repo().join(format!("conformance/wire/{name}.json"))).unwrap()
}

/// Parsed vendored wire example.
pub fn wire(name: &str) -> Value {
    json::parse(&wire_text(name)).unwrap()
}

/// The vendored Dhrithi golden vectors.
pub fn vectors() -> Vec<Value> {
    let text = std::fs::read_to_string(repo().join("conformance/vectors/dhrithi-v1.json")).unwrap();
    match json::parse_with(&text, Limits::BATCH).unwrap() {
        Value::Array(v) => v,
        _ => panic!("vectors must be an array"),
    }
}

/// Vectors of one operation.
pub fn suite(op: &str) -> Vec<Value> {
    vectors()
        .into_iter()
        .filter(|v| v.get("operation").and_then(Value::as_str) == Some(op))
        .collect()
}

/// Replace one field of an object (returns a new value).
pub fn with(v: &Value, key: &str, new: Value) -> Value {
    let mut m = v.as_object().unwrap().clone();
    m.insert(key.to_owned(), new);
    Value::Object(m)
}

/// Remove one field of an object.
pub fn without(v: &Value, key: &str) -> Value {
    let mut m = v.as_object().unwrap().clone();
    m.remove(key);
    Value::Object(m)
}

/// The fixture bundle digest.
pub const FIXTURE_DIGEST: &str = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7";
