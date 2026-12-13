//! Native timings of the core (no Python, no JSON bridge), printed as one JSON object.
//! Run: `cargo run --release -p dhrithi-core --example bench`. Used by `benchmarks/bench.py`.

use dhrithi_core::json::{self, Value};
use dhrithi_core::store::{memory::MemoryStore, Scope};
use dhrithi_core::{coverage, import};
use std::time::Instant;

const BUNDLE: &str = include_str!("../../../conformance/wire/contract.json");
const RECEIPT: &str = include_str!("../../../conformance/wire/receipt.json");
const DECISION: &str = include_str!("../../../conformance/wire/decision.json");

fn median_us(runs: usize, iters: usize, mut f: impl FnMut()) -> f64 {
    let mut samples: Vec<f64> = (0..runs)
        .map(|_| {
            let t = Instant::now();
            for _ in 0..iters {
                f();
            }
            t.elapsed().as_secs_f64() * 1e6 / iters as f64
        })
        .collect();
    samples.sort_by(f64::total_cmp);
    samples[runs / 2]
}

fn big_bundle(n: usize) -> (Value, Value) {
    let rule = |i: usize| {
        format!(
            r#"{{"rule_id":"rule-{i}","source_id":"GUIDE-17@r7","operation":"retrieve","scope":"root_run","unit":"reserved_attempts","enforcement_point":"before_dispatch","required_mode":"enforce","limit_inclusive":{i}}}"#
        )
    };
    let claim = |i: usize| {
        format!(
            r#"{{"rule_id":"rule-{i}","operation":"retrieve","scope":"root_run","unit":"reserved_attempts","enforcement_point":"before_dispatch","mode":"enforce"}}"#
        )
    };
    let rules: Vec<String> = (0..n).map(rule).collect();
    let bundle = json::parse_with(
        &format!(
            r#"{{"schema":"dhrithi.contract/1","subject":"guide-agent","release_id":"guide-r7","rules":[{}]}}"#,
            rules.join(",")
        ),
        json::Limits::BATCH,
    )
    .unwrap();
    let digest = json::content_digest(&bundle).unwrap();
    let claims: Vec<String> = (0..n).map(claim).collect();
    let receipt = json::parse_with(
        &format!(
            r#"{{"schema":"dhrithi.receipt/1","producer":"p","deployment_id":"d","subject":"guide-agent","release_id":"guide-r7","bundle_sha256":"{digest}","coverage":[{}]}}"#,
            claims.join(",")
        ),
        json::Limits::BATCH,
    )
    .unwrap();
    (bundle, receipt)
}

fn main() {
    let bundle = json::parse(BUNDLE).unwrap();
    let receipt = json::parse(RECEIPT).unwrap();
    let digest_small = median_us(7, 20_000, || {
        let v = json::parse(BUNDLE).unwrap();
        std::hint::black_box(json::content_digest(&v).unwrap());
    });
    let (big, big_receipt) = big_bundle(1000);
    let big_text = json::to_string(&big);
    let digest_large = median_us(7, 50, || {
        let v = json::parse_with(&big_text, json::Limits::BATCH).unwrap();
        std::hint::black_box(json::content_digest(&v).unwrap());
    });
    let coverage_small = median_us(7, 20_000, || {
        std::hint::black_box(coverage::assess(&bundle, &receipt, "guide-canary-01", None).unwrap());
    });
    let coverage_large = median_us(7, 50, || {
        std::hint::black_box(coverage::assess(&big, &big_receipt, "d", None).unwrap());
    });
    let base = json::parse(DECISION).unwrap();
    let events: Vec<String> = (0..10_000)
        .map(|i| {
            let mut m = base.as_object().unwrap().clone();
            m.insert("event_id".into(), Value::Str(format!("evt-{}", i % 8000)));
            json::to_string(&Value::Object(m))
        })
        .collect();
    let import_10k = median_us(5, 1, || {
        let store = MemoryStore::new(Scope::new("bench", None).unwrap());
        for e in &events {
            std::hint::black_box(import::record_event(&store, e, None).unwrap());
        }
    });
    println!(
        "{{\"digest_small_us\":{digest_small:.3},\"digest_large_us\":{digest_large:.3},\"coverage_small_us\":{coverage_small:.3},\"coverage_large_us\":{coverage_large:.3},\"import_10k_memory_us\":{import_10k:.1}}}"
    );
}
