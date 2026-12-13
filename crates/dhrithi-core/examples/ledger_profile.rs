//! Where the time goes in the core paths (profiling aid for the ledger benchmarks).
//! Run: `cargo run --release -p dhrithi-core --example ledger_profile`.

use dhrithi_core::json::{self, Limits};
use dhrithi_core::{api, wire};
use std::time::Instant;

const DECISION: &str = include_str!("../../../conformance/wire/decision.json");

fn per_call_us(iters: usize, mut f: impl FnMut()) -> f64 {
    let mut best = f64::MAX;
    for _ in 0..5 {
        let t = Instant::now();
        for _ in 0..iters {
            f();
        }
        best = best.min(t.elapsed().as_secs_f64() * 1e6 / iters as f64);
    }
    best
}

fn main() {
    let n = 50_000;
    let v = json::parse(DECISION).unwrap();
    let canon = json::canonical_string(&v).unwrap();
    println!(
        "parse            {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::parse_with(DECISION, Limits::RECORD).unwrap());
        })
    );
    println!(
        "validate tree    {:.3}",
        per_call_us(n, || {
            std::hint::black_box(wire::decision(&v, "$").unwrap());
        })
    );
    println!(
        "check_profile    {:.3}",
        per_call_us(n, || {
            json::check_profile(&v).unwrap();
        })
    );
    println!(
        "to_string        {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::to_string(&v));
        })
    );
    println!(
        "sha256_hex       {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::sha256_hex(canon.as_bytes()));
        })
    );
    println!(
        "api::canonical   {:.3}",
        per_call_us(n, || {
            std::hint::black_box(api::canonical(DECISION));
        })
    );
    println!(
        "api::validate    {:.3}",
        per_call_us(n, || {
            std::hint::black_box(api::validate(DECISION, ""));
        })
    );
    println!(
        "one-pass digest  {:.3}",
        per_call_us(n, || {
            std::hint::black_box(dhrithi_core::batch::digest(DECISION.as_bytes()).unwrap());
        })
    );
    println!(
        "check (bytes)    {:.3}",
        per_call_us(n, || {
            std::hint::black_box(dhrithi_core::batch::check(DECISION.as_bytes(), None));
        })
    );
    let cb = canon.as_bytes();
    println!(
        "one-pass canon in {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::canonicalize(cb, Limits::BATCH).unwrap());
        })
    );
    println!(
        "one-pass pretty   {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::canonicalize(DECISION.as_bytes(), Limits::BATCH).unwrap());
        })
    );
    println!(
        "parse canon in    {:.3}",
        per_call_us(n, || {
            std::hint::black_box(json::parse_with(&canon, Limits::RECORD).unwrap());
        })
    );
    println!("bytes {}", canon.len());
}
