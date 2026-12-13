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
    let (open_us, batch_us, mem_us) = sqlite_batch(&v);
    let floor = raw_sql_floor();
    println!(
        "{{\"sqlite_open_us\":{open_us:.1},\"sqlite_batch_us\":{batch_us:.3},\"memory_batch_us\":{mem_us:.3},\"raw_sql_floor_us\":{floor:.3}}}"
    );
}

/// The SQL work alone for the same 2000-event batch on the store's v1 table layout (lookup by the
/// unique key, then insert with AUTOINCREMENT), in one IMMEDIATE transaction with WAL and
/// synchronous=FULL: the floor below which a lookup-then-insert batch cannot go on this machine.
fn raw_sql_floor() -> f64 {
    use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
    let dir = std::env::temp_dir().join("dhrithi-ledger-profile");
    std::fs::create_dir_all(&dir).unwrap();
    let payload = "x".repeat(578);
    let mut best = f64::MAX;
    for _ in 0..7 {
        let p = dir.join("raw.db");
        for e in ["", "-wal", "-shm"] {
            let _ = std::fs::remove_file(format!("{}{e}", p.display()));
        }
        let mut c = Connection::open(&p).unwrap();
        c.pragma_update(None, "journal_mode", "WAL").unwrap();
        c.pragma_update(None, "synchronous", "FULL").unwrap();
        c.execute_batch(
            "CREATE TABLE e (sequence INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL,
             dep TEXT NOT NULL, major INTEGER NOT NULL, producer TEXT NOT NULL, event_id TEXT NOT NULL,
             sha TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE (tenant, dep, major, producer, event_id));",
        )
        .unwrap();
        let t = Instant::now();
        let tx = c
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .unwrap();
        {
            let mut sel = tx
                .prepare("SELECT sequence, sha, payload FROM e WHERE tenant = ?1 AND dep = ?2 AND major = ?3 AND producer = ?4 AND event_id = ?5")
                .unwrap();
            let mut ins = tx
                .prepare("INSERT INTO e (tenant, dep, major, producer, event_id, sha, payload) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)")
                .unwrap();
            for i in 0..2000 {
                let id = format!("evt-{}", i % 1600);
                let found: Option<i64> = sel
                    .query_row(params!["t", "*", 1, "fixture-runtime", id], |r| r.get(0))
                    .optional()
                    .unwrap();
                if found.is_none() {
                    ins.execute(params![
                        "t",
                        "*",
                        1,
                        "fixture-runtime",
                        id,
                        "0".repeat(64),
                        payload
                    ])
                    .unwrap();
                }
            }
        }
        tx.commit().unwrap();
        best = best.min(t.elapsed().as_secs_f64());
    }
    best * 1e6 / 2000.0
}

/// SQLite batch import of 2000 events (1600 distinct keys) into a fresh file: total and the share
/// spent outside SQLite (the same batch into the in-memory store).
fn sqlite_batch(base: &json::Value) -> (f64, f64, f64) {
    use dhrithi_core::import;
    use dhrithi_core::store::memory::MemoryStore;
    use dhrithi_core::store::sqlite::SqliteStore;
    use dhrithi_core::store::Scope;
    let n = 2000;
    let raws: Vec<Vec<u8>> = (0..n)
        .map(|i| {
            let mut m = base.as_object().unwrap().clone();
            m.insert("event_id".into(), format!("evt-{}", i % 1600).into());
            json::to_string(&json::Value::Object(m)).into_bytes()
        })
        .collect();
    let refs: Vec<&[u8]> = raws.iter().map(Vec::as_slice).collect();
    let dir = std::env::temp_dir().join("dhrithi-ledger-profile");
    std::fs::create_dir_all(&dir).unwrap();
    let mut best = (f64::MAX, f64::MAX, f64::MAX);
    for _ in 0..7 {
        let path = dir.join("p.db");
        for ext in ["", "-wal", "-shm"] {
            let _ = std::fs::remove_file(format!("{}{ext}", path.display()));
        }
        let t = Instant::now();
        let s = SqliteStore::open(&path, Scope::new("t", None).unwrap()).unwrap();
        let opened = t.elapsed().as_secs_f64();
        let t = Instant::now();
        import::record_many(&s, &refs, None).unwrap();
        let batch = t.elapsed().as_secs_f64();
        let m = MemoryStore::new(Scope::new("t", None).unwrap());
        let t = Instant::now();
        import::record_many(&m, &refs, None).unwrap();
        let mem = t.elapsed().as_secs_f64();
        best = (best.0.min(opened), best.1.min(batch), best.2.min(mem));
    }
    (
        best.0 * 1e6,
        best.1 * 1e6 / n as f64,
        best.2 * 1e6 / n as f64,
    )
}
