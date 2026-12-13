//! A tenant is used either pinned (with a deployment_id) or unpinned in one store, never both:
//! the mode is recorded at the tenant's first write and the other mode is refused with
//! `store_scope_mode_mismatch`, for reads and writes, in both stores and across reopening.

mod common;

use common::*;
use dhrithi_core::budget::{self, ReserveStatus};
use dhrithi_core::error::{Code, Error};
use dhrithi_core::import::record_event;
use dhrithi_core::json::{self, obj, Value};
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

fn unpinned() -> Scope {
    Scope::new("tenant-a", None).unwrap()
}

fn pinned(deployment: &str) -> Scope {
    Scope::new("tenant-a", Some(deployment)).unwrap()
}

fn event_for(deployment: &str) -> String {
    json::to_string(&with(&wire("decision"), "deployment_id", deployment.into()))
}

fn assert_mismatch(e: &Error, recorded: &str) {
    assert_eq!(e.code, Code::StoreScopeModeMismatch, "{e:?}");
    let needle = format!("is used {recorded} in this store");
    assert!(e.message.contains(&needle), "{}", e.message);
}

/// A reservation request for the fixture's retrieval rule (limit 3).
fn req(action_key: &str) -> Value {
    obj([
        ("schema", "dhrithi.reservation/1".into()),
        ("producer", "fixture-runtime".into()),
        ("deployment_id", "guide-canary-01".into()),
        ("subject", "guide-agent".into()),
        ("release_id", "guide-r7".into()),
        ("bundle_sha256", FIXTURE_DIGEST.into()),
        ("run_id", "guide-17".into()),
        ("trace_id", "trace-17".into()),
        ("rule_id", "retrieval-attempt-ceiling".into()),
        ("operation", "retrieve".into()),
        ("scope", "root_run".into()),
        ("unit", "reserved_attempts".into()),
        ("enforcement_point", "before_dispatch".into()),
        ("action_key", action_key.into()),
        ("action_id", format!("action-{action_key}").into()),
        ("lease_id", format!("lease-{action_key}").into()),
        ("epoch", 1i64.into()),
        ("worker_id", format!("worker-{action_key}").into()),
        ("requested_increment", 1i64.into()),
        ("limit_inclusive", 3i64.into()),
        ("time", "2026-01-01T00:00:09Z".into()),
    ])
}

/// Two handles on one tenant, opened before any write: the first write fixes the mode, the
/// other handle can then neither accept the same event again nor read.
fn same_event_once(first: &dyn EvidenceStore, second: &dyn EvidenceStore) {
    let text = event_for("guide-canary-01");
    let r = record_event(first, &text, None).unwrap();
    assert_eq!(r.status, ImportStatus::Accepted);
    let e = record_event(second, &text, None).unwrap_err();
    assert_mismatch(&e, "unpinned");
    assert_mismatch(&second.events().unwrap_err(), "unpinned");
    assert_mismatch(&second.conflicts().unwrap_err(), "unpinned");
    assert_eq!(first.events().unwrap().len(), 1);
}

#[test]
fn memory_same_event_cannot_be_accepted_twice_through_mixed_handles() {
    let a = MemoryStore::new(unpinned());
    let b = a.with_scope(pinned("guide-canary-01"));
    same_event_once(&a, &b);
}

#[test]
fn sqlite_same_event_cannot_be_accepted_twice_through_mixed_handles() {
    let path = tmpdir("mode-same-event").join("e.db");
    let a = SqliteStore::open(&path, unpinned()).unwrap();
    let b = SqliteStore::open(&path, pinned("guide-canary-01")).unwrap();
    same_event_once(&a, &b);
}

#[test]
fn sqlite_scope_mode_refusal_survives_close_and_reopen() {
    let path = tmpdir("mode-reopen").join("e.db");
    {
        let s = SqliteStore::open(&path, pinned("guide-canary-01")).unwrap();
        record_event(&s, &event_for("guide-canary-01"), None).unwrap();
    }
    for _ in 0..2 {
        let e = SqliteStore::open(&path, unpinned()).unwrap_err();
        assert_mismatch(&e, "pinned");
    }
    // The recorded mode still works, and other tenants are free to choose.
    let s = SqliteStore::open(&path, pinned("guide-canary-01")).unwrap();
    assert_eq!(s.events().unwrap().len(), 1);
    let other = SqliteStore::open(&path, Scope::new("tenant-b", None).unwrap()).unwrap();
    record_event(&other, &event_for("guide-canary-01"), None).unwrap();
}

fn two_pinned(a: &dyn EvidenceStore, b: &dyn EvidenceStore) {
    assert_eq!(
        record_event(a, &event_for("dep-a"), None).unwrap().status,
        ImportStatus::Accepted
    );
    assert_eq!(
        record_event(b, &event_for("dep-b"), None).unwrap().status,
        ImportStatus::Accepted
    );
    // Separate namespaces: each sees only its own event.
    assert_eq!(a.events().unwrap().len(), 1);
    assert_eq!(b.events().unwrap().len(), 1);
    assert!(a.events().unwrap()[0].payload.contains("dep-a"));
    assert!(b.events().unwrap()[0].payload.contains("dep-b"));
}

#[test]
fn memory_two_pinned_deployments_work_side_by_side() {
    let a = MemoryStore::new(pinned("dep-a"));
    let b = a.with_scope(pinned("dep-b"));
    two_pinned(&a, &b);
    let e = record_event(&a.with_scope(unpinned()), &event_for("dep-a"), None).unwrap_err();
    assert_mismatch(&e, "pinned");
}

#[test]
fn sqlite_two_pinned_deployments_work_side_by_side() {
    let path = tmpdir("mode-two-pinned").join("e.db");
    let a = SqliteStore::open(&path, pinned("dep-a")).unwrap();
    let b = SqliteStore::open(&path, pinned("dep-b")).unwrap();
    two_pinned(&a, &b);
}

#[test]
fn memory_budget_refuses_the_second_mode() {
    let a = MemoryStore::new(unpinned());
    let b = a.with_scope(pinned("guide-canary-01"));
    for k in ["k1", "k2", "k3"] {
        let r = budget::reserve(&a, json::to_string(&req(k)).as_bytes()).unwrap();
        assert_eq!(r.status, ReserveStatus::Admitted);
    }
    let e = budget::reserve(&b, json::to_string(&req("k4")).as_bytes()).unwrap_err();
    assert_mismatch(&e, "unpinned");
    let r = budget::reserve(&a, json::to_string(&req("k4")).as_bytes()).unwrap();
    assert_ne!(r.status, ReserveStatus::Admitted);
}

/// Pinned and unpinned handles race for the same root run on a fresh file (first use of the
/// ledger, so the format migration races too): exactly 3 admitted, the losing mode refused.
#[test]
fn concurrent_pinned_and_unpinned_race_keeps_the_budget_ceiling() {
    for round in 0..20 {
        let path = tmpdir(&format!("mode-race-{round}")).join("m.db");
        let barrier = Arc::new(Barrier::new(8));
        let handles: Vec<_> = (0..8)
            .map(|i| {
                let (path, barrier) = (path.clone(), Arc::clone(&barrier));
                std::thread::spawn(move || {
                    let scope = if i % 2 == 0 {
                        unpinned()
                    } else {
                        pinned("guide-canary-01")
                    };
                    let mode = if i % 2 == 0 { "unpinned" } else { "pinned" };
                    barrier.wait();
                    let s = SqliteStore::open(&path, scope)?;
                    budget::reserve(&s, json::to_string(&req(&format!("k{i}"))).as_bytes())
                        .map(|r| (mode, r.status))
                })
            })
            .collect();
        let results: Vec<_> = handles.into_iter().map(|h| h.join().unwrap()).collect();
        let ok: Vec<_> = results.iter().filter_map(|r| r.as_ref().ok()).collect();
        let admitted = ok
            .iter()
            .filter(|(_, s)| *s == ReserveStatus::Admitted)
            .count();
        assert_eq!(admitted, 3, "round {round}: {results:?}");
        let modes: std::collections::BTreeSet<_> = ok.iter().map(|(m, _)| *m).collect();
        assert_eq!(
            modes.len(),
            1,
            "round {round}: both modes wrote: {results:?}"
        );
        for e in results.iter().filter_map(|r| r.as_ref().err()) {
            assert_eq!(e.code, Code::StoreScopeModeMismatch, "round {round}: {e:?}");
        }
        assert_eq!(
            results.iter().filter(|r| r.is_err()).count(),
            4,
            "round {round}: {results:?}"
        );
    }
}

/// A file written before modes were recorded, holding both modes for one tenant: readable
/// through either mode (so it can be exported), but every write for that tenant is refused.
#[test]
fn legacy_mixed_mode_tenant_refuses_writes_but_stays_readable() {
    let path = tmpdir("mode-legacy").join("e.db");
    {
        let s = SqliteStore::open(&path, unpinned()).unwrap();
        record_event(&s, &event_for("guide-canary-01"), None).unwrap();
    }
    let conn = rusqlite::Connection::open(&path).unwrap();
    conn.execute_batch(
        "DELETE FROM dhrithi_scope_modes;
         INSERT INTO decision_events
             (tenant, deployment_scope, schema_major, producer, event_id, payload_sha256, payload)
         SELECT tenant, 'guide-canary-01', schema_major, producer, event_id, payload_sha256, payload
         FROM decision_events;",
    )
    .unwrap();
    drop(conn);
    for scope in [unpinned(), pinned("guide-canary-01")] {
        let s = SqliteStore::open(&path, scope).unwrap();
        assert_eq!(s.events().unwrap().len(), 1);
        let fresh = with(&wire("decision"), "event_id", "evt-fresh".into());
        let e = record_event(&s, &json::to_string(&fresh), None).unwrap_err();
        assert_eq!(e.code, Code::StoreScopeModeMismatch);
        assert!(e.message.contains("both"), "{}", e.message);
        let e = budget::reserve(&s, json::to_string(&req("k1")).as_bytes()).unwrap_err();
        assert_eq!(e.code, Code::StoreScopeModeMismatch);
    }
}
