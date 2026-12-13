//! The 16 vendored golden vectors (coverage, decision, redelivery, verdict) through the core.

mod common;

use common::*;
use dhrithi_core::json::{self, obj, Value};
use dhrithi_core::store::{memory::MemoryStore, Scope};
use dhrithi_core::{admission, coverage, import, verdict};

fn expected(v: &Value) -> String {
    json::to_string(v.get("expected").unwrap())
}

#[test]
fn coverage_vectors() {
    let suite = suite("coverage");
    assert_eq!(suite.len(), 8);
    for v in suite {
        let input = v.get("input").unwrap();
        let report = coverage::assess(
            input.get("bundle").unwrap(),
            input.get("receipt").unwrap(),
            input.get("expected_deployment").unwrap().as_str().unwrap(),
            None,
        )
        .unwrap();
        let got = json::to_string(&obj([("status", report.status.as_str().into())]));
        assert_eq!(got, expected(&v), "{:?}", v.get("id"));
    }
}

#[test]
fn decision_vectors() {
    let suite = suite("decision");
    assert_eq!(suite.len(), 2);
    for v in suite {
        let i = v.get("input").unwrap();
        let n = |k: &str| i.get(k).unwrap().as_int().unwrap();
        let a = admission::evaluate(n("current"), n("increment"), n("limit")).unwrap();
        let got = json::to_string(&obj([("action", a.action.as_str().into())]));
        assert_eq!(got, expected(&v), "{:?}", v.get("id"));
    }
}

#[test]
fn redelivery_vectors() {
    let suite = suite("redelivery");
    assert_eq!(suite.len(), 3);
    for v in suite {
        let store = MemoryStore::new(Scope::new("conformance", None).unwrap());
        let events = v
            .get("input")
            .unwrap()
            .get("events")
            .unwrap()
            .as_array()
            .unwrap();
        let outcomes: Vec<Value> = events
            .iter()
            .map(|e| {
                let raw = json::to_string(e);
                import::record_value(&store, &raw, e, None)
                    .unwrap()
                    .status
                    .as_str()
                    .into()
            })
            .collect();
        let got = json::to_string(&obj([("outcomes", Value::Array(outcomes))]));
        assert_eq!(got, expected(&v), "{:?}", v.get("id"));
    }
}

#[test]
fn verdict_vectors() {
    let suite = suite("verdict");
    assert_eq!(suite.len(), 3);
    for v in suite {
        let got = verdict::from_value(v.get("input").unwrap()).unwrap();
        let got = json::to_string(&obj([("status", got.status.as_str().into())]));
        assert_eq!(got, expected(&v), "{:?}", v.get("id"));
    }
}
