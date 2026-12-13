//! Decision import through the in-memory and SQLite stores: duplicate, conflict, scope,
//! concurrent writers and persistence across reopening.

mod common;

use common::*;
use dhrithi_core::error::Code;
use dhrithi_core::import::record_event;
use dhrithi_core::json;
use dhrithi_core::store::memory::MemoryStore;
use dhrithi_core::store::sqlite::SqliteStore;
use dhrithi_core::store::{EvidenceStore, ImportStatus, Scope};
use std::path::PathBuf;
use std::sync::{Arc, Barrier};

fn tmpdir(name: &str) -> PathBuf {
    let d = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn scope() -> Scope {
    Scope::new("tenant-a", None).unwrap()
}

fn event_text(trace: &str) -> String {
    json::to_string(&with(&wire("decision"), "trace_id", trace.into()))
}

fn exercise(store: &dyn EvidenceStore) {
    let first = record_event(store, &event_text("trace-17"), None).unwrap();
    assert_eq!(first.status, ImportStatus::Accepted);
    // Same bytes again: duplicate, original receipt returned.
    let dup = record_event(store, &event_text("trace-17"), None).unwrap();
    assert_eq!(dup.status, ImportStatus::Duplicate);
    assert_eq!(dup.event, first.event);
    // Pretty-printed with another key order: same canonical digest, still a duplicate.
    let dup2 = record_event(store, &wire_text("decision"), None).unwrap();
    assert_eq!(dup2.status, ImportStatus::Duplicate);
    // Changed content: conflict; the first payload is preserved.
    let c = record_event(store, &event_text("trace-conflict"), None).unwrap();
    assert_eq!(c.status, ImportStatus::Conflict);
    assert_eq!(c.event, first.event);
    let rec = c.conflict.unwrap();
    assert_eq!(rec.original_sequence, first.event.sequence);
    assert_ne!(rec.conflicting_sha256, rec.original_sha256);
    let events = store.events().unwrap();
    assert_eq!(events.len(), 1);
    assert!(events[0].payload.contains("\"trace_id\":\"trace-17\""));
    assert_eq!(store.conflicts().unwrap().len(), 1);
}

#[test]
fn memory_store_duplicate_and_conflict() {
    exercise(&MemoryStore::new(scope()));
}

#[test]
fn sqlite_store_duplicate_and_conflict_survive_reopen() {
    let path = tmpdir("reopen").join("evidence.db");
    let first_seq = {
        let s = SqliteStore::open(&path, scope()).unwrap();
        exercise(&s);
        s.events().unwrap()[0].sequence
    };
    let s = SqliteStore::open(&path, scope()).unwrap();
    let again = record_event(&s, &event_text("trace-17"), None).unwrap();
    assert_eq!(again.status, ImportStatus::Duplicate);
    assert_eq!(again.event.sequence, first_seq);
    let c = record_event(&s, &event_text("trace-other"), None).unwrap();
    assert_eq!(c.status, ImportStatus::Conflict);
    assert_eq!(s.conflicts().unwrap().len(), 2);
}

#[test]
fn concurrent_writers_on_separate_connections_accept_exactly_once() {
    for round in 0..5 {
        let path = tmpdir(&format!("race-{round}")).join("evidence.db");
        // Create the file first so every thread races on the import, not the migration.
        drop(SqliteStore::open(&path, scope()).unwrap());
        let n = 16;
        let barrier = Arc::new(Barrier::new(n));
        let handles: Vec<_> = (0..n)
            .map(|_| {
                let (path, barrier) = (path.clone(), Arc::clone(&barrier));
                std::thread::spawn(move || {
                    let s = SqliteStore::open(&path, scope()).unwrap();
                    barrier.wait();
                    record_event(&s, &event_text("trace-17"), None)
                        .unwrap()
                        .status
                })
            })
            .collect();
        let statuses: Vec<ImportStatus> = handles.into_iter().map(|h| h.join().unwrap()).collect();
        let accepted = statuses
            .iter()
            .filter(|s| **s == ImportStatus::Accepted)
            .count();
        assert_eq!(accepted, 1, "round {round}: {statuses:?}");
        assert!(statuses
            .iter()
            .all(|s| matches!(s, ImportStatus::Accepted | ImportStatus::Duplicate)));
    }
}

#[test]
fn concurrent_first_open_migrates_once() {
    let path = tmpdir("first-open").join("evidence.db");
    let barrier = Arc::new(Barrier::new(8));
    let handles: Vec<_> = (0..8)
        .map(|i| {
            let (path, barrier) = (path.clone(), Arc::clone(&barrier));
            std::thread::spawn(move || {
                barrier.wait();
                let s = SqliteStore::open(&path, scope()).unwrap();
                record_event(&s, &event_text(&format!("trace-{i}")), None)
                    .unwrap()
                    .status
            })
        })
        .collect();
    let statuses: Vec<ImportStatus> = handles.into_iter().map(|h| h.join().unwrap()).collect();
    assert_eq!(
        statuses
            .iter()
            .filter(|s| **s == ImportStatus::Accepted)
            .count(),
        1
    );
    assert_eq!(
        statuses
            .iter()
            .filter(|s| **s == ImportStatus::Conflict)
            .count(),
        7
    );
}

#[test]
fn shared_handle_across_threads_accepts_exactly_once() {
    let store = Arc::new(MemoryStore::new(scope()));
    let barrier = Arc::new(Barrier::new(32));
    let handles: Vec<_> = (0..32)
        .map(|_| {
            let (store, barrier) = (Arc::clone(&store), Arc::clone(&barrier));
            std::thread::spawn(move || {
                barrier.wait();
                record_event(store.as_ref(), &event_text("trace-17"), None)
                    .unwrap()
                    .status
            })
        })
        .collect();
    let accepted = handles
        .into_iter()
        .map(|h| h.join().unwrap())
        .filter(|s| *s == ImportStatus::Accepted)
        .count();
    assert_eq!(accepted, 1);
}

#[test]
fn rejections_keep_a_reason_code_and_no_payload() {
    let path = tmpdir("reject").join("evidence.db");
    let s = SqliteStore::open(&path, scope()).unwrap();
    let v2 = json::to_string(&with(
        &wire("decision"),
        "schema",
        "dhrithi.decision/2".into(),
    ));
    assert_eq!(
        record_event(&s, &v2, None).unwrap_err().code,
        Code::UnsupportedMajor
    );
    assert_eq!(
        record_event(&s, r#"{"a":1,"a":1}"#, None).unwrap_err().code,
        Code::DuplicateKey
    );
    let r = s.rejections().unwrap();
    assert_eq!(
        r.iter().map(|r| r.code.as_str()).collect::<Vec<_>>(),
        ["unsupported_major", "duplicate_key"]
    );
    assert_eq!(r[0].producer.as_deref(), Some("fixture-runtime"));
    assert_eq!(r[0].raw_sha256, json::sha256_hex(v2.as_bytes()));
    assert!(s.events().unwrap().is_empty());
}

#[test]
fn scopes_isolate_tenants_and_pinned_deployments() {
    let path = tmpdir("scope").join("evidence.db");
    let a = SqliteStore::open(&path, scope()).unwrap();
    let b = SqliteStore::open(&path, Scope::new("tenant-b", None).unwrap()).unwrap();
    assert_eq!(
        record_event(&a, &event_text("t"), None).unwrap().status,
        ImportStatus::Accepted
    );
    assert_eq!(
        record_event(&b, &event_text("t"), None).unwrap().status,
        ImportStatus::Accepted
    );
    // A pinned handle (on a tenant not used unpinned) refuses another deployment's event.
    let pinned = SqliteStore::open(
        &path,
        Scope::new("tenant-c", Some("guide-canary-02")).unwrap(),
    )
    .unwrap();
    let e = record_event(&pinned, &event_text("t"), None).unwrap_err();
    assert_eq!(e.code, Code::OutOfScope);
    // tenant-a is used unpinned, so a pinned handle on it is refused at open.
    let e = SqliteStore::open(
        &path,
        Scope::new("tenant-a", Some("guide-canary-02")).unwrap(),
    )
    .unwrap_err();
    assert_eq!(e.code, Code::StoreScopeModeMismatch);
    // Unpinned: a redelivery that changes the deployment is a conflict, not a second event.
    let moved = json::to_string(&with(
        &with(&wire("decision"), "trace_id", "t".into()),
        "deployment_id",
        "guide-canary-02".into(),
    ));
    assert_eq!(
        record_event(&a, &moved, None).unwrap().status,
        ImportStatus::Conflict
    );
}

#[test]
fn import_can_join_to_the_bundle() {
    let s = MemoryStore::new(scope());
    let bundle = wire("contract");
    assert_eq!(
        record_event(&s, &wire_text("decision"), Some(&bundle))
            .unwrap()
            .status,
        ImportStatus::Accepted
    );
    let other_rule = json::to_string(&with(
        &with(&wire("decision"), "rule_id", "other".into()),
        "event_id",
        "evt-9".into(),
    ));
    let e = record_event(&s, &other_rule, Some(&bundle)).unwrap_err();
    assert_eq!(e.code, Code::BundleJoinFailed);
    let other_bundle = with(&bundle, "release_id", "guide-r8".into());
    let e = record_event(&s, &wire_text("decision"), Some(&other_bundle)).unwrap_err();
    assert!(e.issues.iter().any(|i| i.path == "$.event.bundle_sha256"));
}

#[test]
fn newer_store_format_is_refused() {
    let path = tmpdir("format").join("evidence.db");
    drop(SqliteStore::open(&path, scope()).unwrap());
    let conn = rusqlite_conn(&path);
    conn.execute(
        "UPDATE dhrithi_meta SET value = '99' WHERE key = 'format_version'",
        [],
    )
    .unwrap();
    drop(conn);
    let e = SqliteStore::open(&path, scope()).unwrap_err();
    assert_eq!(e.code, Code::StoreFormatUnsupported);
}

fn rusqlite_conn(path: &std::path::Path) -> rusqlite::Connection {
    rusqlite::Connection::open(path).unwrap()
}
