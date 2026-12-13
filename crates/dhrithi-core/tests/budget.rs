//! DHR-BUDGET: the root-run budget ledger in both stores — atomic reservation under a race,
//! retry-key replay, identity conflict, settlement of a timeout after dispatch, fencing.

mod common;

use common::*;
use dhrithi_core::budget::{self, ObserveStatus, ReserveStatus};
use dhrithi_core::error::Code;
use dhrithi_core::json::{self, obj, Value};
use dhrithi_core::store::memory::MemoryStore;
use dhrithi_core::store::sqlite::SqliteStore;
use dhrithi_core::store::{EventKey, EvidenceStore, Scope};
use dhrithi_core::wire;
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

/// A reservation request for the fixture's retrieval rule (limit 3).
fn req(action_key: &str, lease: &str, epoch: u64) -> Value {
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
        ("lease_id", lease.into()),
        ("epoch", epoch.into()),
        ("worker_id", format!("worker-{lease}").into()),
        ("requested_increment", 1i64.into()),
        ("limit_inclusive", 3i64.into()),
        ("time", "2026-01-01T00:00:09Z".into()),
    ])
}

fn reserve(store: &dyn EvidenceStore, v: &Value) -> budget::ReserveOutcome {
    budget::reserve(store, json::to_string(v).as_bytes()).unwrap()
}

fn settle(
    store: &dyn EvidenceStore,
    key: &str,
    lease: &str,
    epoch: u64,
    obs: &str,
) -> budget::ObserveOutcome {
    let c = obj([
        ("schema", "dhrithi.settlement/1".into()),
        ("run_id", "guide-17".into()),
        ("action_key", key.into()),
        ("lease_id", lease.into()),
        ("epoch", epoch.into()),
        ("observation", obs.into()),
        ("time", "2026-01-01T00:00:10Z".into()),
    ]);
    budget::observe(store, json::to_string(&c).as_bytes()).unwrap()
}

fn used(store: &dyn EvidenceStore) -> i64 {
    let s = budget::state(store, "guide-17").unwrap();
    s.get("ledgers").unwrap().as_array().unwrap()[0]
        .get("used")
        .unwrap()
        .as_int()
        .unwrap()
}

/// One race round: two committed reservations, then two distinct workers (each with its own store
/// handle) released together by a barrier against the last slot.
fn race_round(a: Arc<dyn EvidenceStore>, b: Arc<dyn EvidenceStore>) {
    assert_eq!(
        reserve(a.as_ref(), &req("first", "lease-0", 1)).status,
        ReserveStatus::Admitted
    );
    assert_eq!(
        reserve(a.as_ref(), &req("second", "lease-0", 1)).status,
        ReserveStatus::Admitted
    );
    let barrier = Arc::new(Barrier::new(2));
    let handles: Vec<_> = [(a.clone(), "w1"), (b.clone(), "w2")]
        .into_iter()
        .map(|(store, w)| {
            let barrier = barrier.clone();
            std::thread::spawn(move || {
                let r = req(&format!("retry-{w}"), &format!("lease-{w}"), 1);
                barrier.wait();
                reserve(store.as_ref(), &r)
            })
        })
        .collect();
    let outs: Vec<_> = handles.into_iter().map(|h| h.join().unwrap()).collect();
    let admitted: Vec<_> = outs
        .iter()
        .filter(|o| o.status == ReserveStatus::Admitted)
        .collect();
    let rejected: Vec<_> = outs
        .iter()
        .filter(|o| o.status == ReserveStatus::Rejected)
        .collect();
    assert_eq!(admitted.len(), 1, "exactly one new reservation: {outs:?}");
    assert_eq!(rejected.len(), 1);
    assert!(admitted[0].new_reservation && !rejected[0].new_reservation);
    assert_eq!(rejected[0].used_before, Some(3));
    assert_eq!(rejected[0].used_after, Some(3));
    assert_ne!(rejected[0].decision_id, admitted[0].decision_id);
    assert_eq!(used(a.as_ref()), 3);
    // Every decision (three admissions, one rejection) is a stored dhrithi.decision/1 event.
    let events = a.events().unwrap();
    assert_eq!(events.len(), 4);
    for e in &events {
        wire::decision(&json::parse(&e.payload).unwrap(), "$").unwrap();
    }
}

#[test]
fn dhr_budget_ac01_two_workers_race_for_the_last_slot_sqlite_threads() {
    let dir = tmpdir("budget-race-sqlite");
    for round in 0..60 {
        let path = dir.join(format!("r{round}.db"));
        let a: Arc<dyn EvidenceStore> = Arc::new(SqliteStore::open(&path, scope()).unwrap());
        let b: Arc<dyn EvidenceStore> = Arc::new(SqliteStore::open(&path, scope()).unwrap());
        race_round(a, b);
    }
}

#[test]
fn dhr_budget_ac01_two_workers_race_for_the_last_slot_memory_threads() {
    for _ in 0..300 {
        let a = MemoryStore::new(scope());
        let b = a.with_scope(scope());
        race_round(Arc::new(a), Arc::new(b));
    }
}

fn each_store(name: &str, f: impl Fn(&dyn EvidenceStore)) {
    f(&MemoryStore::new(scope()));
    let dir = tmpdir(name);
    f(&SqliteStore::open(&dir.join("s.db"), scope()).unwrap());
}

#[test]
fn dhr_budget_ac02_retransmission_after_lost_ack_returns_the_prior_decision() {
    each_store("budget-ac02", |s| {
        let first = reserve(s, &req("a1", "lease-1", 1));
        assert_eq!(first.status, ReserveStatus::Admitted);
        // The acknowledgement is lost; the worker retransmits the identical request.
        let again = reserve(s, &req("a1", "lease-1", 1));
        assert_eq!(again.status, ReserveStatus::Replay);
        assert!(!again.new_reservation);
        assert_eq!(again.admitted, Some(true));
        assert_eq!(again.decision_id, first.decision_id);
        assert_eq!(again.decision, first.decision);
        assert_eq!(used(s), 1);
        // A resumed worker (new epoch, new time and trace) repeating the same action: still a replay.
        let mut resumed = with(
            &req("a1", "lease-1", 2),
            "time",
            "2026-01-01T00:01:00Z".into(),
        );
        resumed = with(&resumed, "trace_id", "trace-resumed".into());
        let r = reserve(s, &resumed);
        assert_eq!(r.status, ReserveStatus::Replay);
        assert_eq!(used(s), 1);
        assert_eq!(s.events().unwrap().len(), 1, "no new decision event");
        // A rejected decision replays as rejected.
        reserve(s, &req("a2", "lease-1", 1));
        reserve(s, &req("a3", "lease-1", 1));
        let rej = reserve(s, &req("a4", "lease-1", 1));
        assert_eq!(rej.status, ReserveStatus::Rejected);
        let rej2 = reserve(s, &req("a4", "lease-1", 1));
        assert_eq!(
            (rej2.status, rej2.admitted),
            (ReserveStatus::Replay, Some(false))
        );
        assert_eq!(used(s), 3);
    });
}

#[test]
fn dhr_budget_ac03_same_key_with_a_different_request_is_an_identity_conflict() {
    each_store("budget-ac03", |s| {
        let first = reserve(s, &req("a1", "lease-1", 1));
        assert_eq!(first.status, ReserveStatus::Admitted);
        for (field, value) in [
            ("operation", Value::from("search")),
            ("requested_increment", Value::from(2i64)),
            ("action_id", Value::from("action-other")),
            ("rule_id", Value::from("other-rule")),
        ] {
            let out = reserve(s, &with(&req("a1", "lease-1", 1), field, value));
            assert_eq!(out.status, ReserveStatus::IdentityConflict, "{field}");
            assert_eq!(out.reason.as_deref(), Some("identity_conflict"));
            assert!(out.decision.is_none() && !out.new_reservation);
        }
        assert_eq!(used(s), 1);
        let st = budget::state(s, "guide-17").unwrap();
        let conflicts = st
            .get("events")
            .unwrap()
            .as_array()
            .unwrap()
            .iter()
            .filter(|e| e.get("status").and_then(Value::as_str) == Some("identity_conflict"))
            .count();
        assert_eq!(
            conflicts, 4,
            "each conflict is attributable in the audit log"
        );
    });
}

#[test]
fn dhr_budget_ac04_timeout_after_dispatch_counts_once_and_stays_terminal() {
    each_store("budget-ac04", |s| {
        reserve(s, &req("a1", "lease-1", 1));
        assert_eq!(
            settle(s, "a1", "lease-1", 1, "dispatched").status,
            ObserveStatus::Recorded
        );
        let t = settle(s, "a1", "lease-1", 1, "timeout");
        assert_eq!(
            (t.status, t.terminal.as_deref()),
            (ObserveStatus::Recorded, Some("timeout"))
        );
        assert_eq!(t.used, Some(1), "the timed-out attempt stays counted");
        // A late success after the timeout: kept out, the timeout remains terminal.
        let late = settle(s, "a1", "lease-1", 1, "succeeded");
        assert_eq!(late.status, ObserveStatus::TerminalConflict);
        assert_eq!(late.terminal.as_deref(), Some("timeout"));
        assert_eq!(
            settle(s, "a1", "lease-1", 1, "timeout").status,
            ObserveStatus::Duplicate
        );
        // No refund for a dispatched attempt, and a replayed acknowledgement adds zero.
        let rel = settle(s, "a1", "lease-1", 1, "released");
        assert_eq!(
            (rel.status, rel.refunded),
            (ObserveStatus::InvalidState, false)
        );
        let replay = reserve(s, &req("a1", "lease-1", 1));
        assert_eq!(replay.status, ReserveStatus::Replay);
        assert_eq!(replay.terminal.as_deref(), Some("timeout"));
        assert_eq!(used(s), 1);
    });
}

#[test]
fn settlement_rules_for_reserved_attempts() {
    each_store("budget-settle", |s| {
        reserve(s, &req("a1", "lease-1", 1));
        // Terminal before dispatch is refused; release of an undispatched reservation refunds.
        assert_eq!(
            settle(s, "a1", "lease-1", 1, "failed").status,
            ObserveStatus::InvalidState
        );
        let rel = settle(s, "a1", "lease-1", 1, "released");
        assert_eq!(
            (rel.status, rel.refunded, rel.used),
            (ObserveStatus::Recorded, true, Some(0))
        );
        assert_eq!(
            settle(s, "a1", "lease-1", 1, "released").status,
            ObserveStatus::Duplicate
        );
        assert_eq!(
            settle(s, "a1", "lease-1", 1, "dispatched").status,
            ObserveStatus::InvalidState
        );
        assert_eq!(
            settle(s, "nope", "lease-1", 1, "dispatched").status,
            ObserveStatus::UnknownAction
        );
        reserve(s, &req("a2", "lease-1", 1));
        settle(s, "a2", "lease-1", 1, "dispatched");
        assert_eq!(
            settle(s, "a2", "lease-1", 1, "dispatched").status,
            ObserveStatus::Duplicate
        );
        // A rejected reservation has nothing to settle.
        let mut full = req("big", "lease-1", 1);
        full = with(&full, "requested_increment", Value::from(5i64));
        assert_eq!(reserve(s, &full).status, ReserveStatus::Rejected);
        assert_eq!(
            settle(s, "big", "lease-1", 1, "dispatched").status,
            ObserveStatus::InvalidState
        );
    });
}

#[test]
fn dhr_budget_fencing_rejects_a_stale_worker_after_a_higher_epoch_is_granted() {
    each_store("budget-fence", |s| {
        assert_eq!(budget::grant_epoch(s, "guide-17", "lease-1").unwrap(), 1);
        reserve(s, &req("a1", "lease-1", 1));
        // The lease expires; a new owner is granted epoch 2.
        assert_eq!(budget::grant_epoch(s, "guide-17", "lease-1").unwrap(), 2);
        let stale = settle(s, "a1", "lease-1", 1, "dispatched");
        assert_eq!(
            (stale.status, stale.reason.as_deref()),
            (ObserveStatus::Fenced, Some("stale_epoch"))
        );
        assert_eq!(
            stale.state.as_deref(),
            Some("reserved"),
            "the stale write changed nothing"
        );
        let stale_res = reserve(s, &req("a2", "lease-1", 1));
        assert_eq!(stale_res.status, ReserveStatus::Fenced);
        assert_eq!(used(s), 1);
        // The new owner reconciles the pending action.
        assert_eq!(
            settle(s, "a1", "lease-1", 2, "dispatched").status,
            ObserveStatus::Recorded
        );
        let other_lease = settle(s, "a1", "lease-9", 5, "timeout");
        assert_eq!(other_lease.reason.as_deref(), Some("lease_mismatch"));
        // A stale worker can still read its recorded decision (a replay writes nothing).
        assert_eq!(
            reserve(s, &req("a1", "lease-1", 1)).status,
            ReserveStatus::Replay
        );
    });
}

#[test]
fn rejected_reservation_has_its_own_decision_and_leaves_the_count() {
    each_store("budget-reject", |s| {
        for k in ["a1", "a2", "a3"] {
            assert_eq!(
                reserve(s, &req(k, "lease-1", 1)).status,
                ReserveStatus::Admitted
            );
        }
        let r = reserve(s, &req("a4", "lease-1", 1));
        assert_eq!(r.status, ReserveStatus::Rejected);
        assert_eq!(
            (r.used_before, r.used_after, r.used),
            (Some(3), Some(3), Some(3))
        );
        let d = json::parse(r.decision.as_deref().unwrap()).unwrap();
        let dec = wire::decision(&d, "$").unwrap();
        assert_eq!(dec.action, "reject_before_dispatch");
        assert_eq!((dec.current, dec.limit_inclusive), (3, 3));
        assert_eq!(Some(dec.event_id), r.decision_id);
        let ids: std::collections::BTreeSet<_> = s
            .events()
            .unwrap()
            .into_iter()
            .map(|e| e.key.event_id)
            .collect();
        assert_eq!(ids.len(), 4);
    });
}

#[test]
fn malformed_and_unsupported_requests_are_errors() {
    let s = MemoryStore::new(scope());
    let code = |v: &Value| {
        budget::reserve(&s, json::to_string(v).as_bytes())
            .unwrap_err()
            .code
    };
    assert_eq!(
        code(&with(&req("a", "l", 1), "unit", "billable_tokens".into())),
        Code::UnsupportedBudgetUnit
    );
    assert_eq!(
        code(&with(&req("a", "l", 1), "unit", "gallons".into())),
        Code::InvalidValue
    );
    assert_eq!(
        code(&with(
            &req("a", "l", 1),
            "schema",
            "dhrithi.reservation/2".into()
        )),
        Code::UnsupportedMajor
    );
    assert_eq!(
        code(&with(&req("a", "l", 1), "epoch", 0i64.into())),
        Code::OutOfRange
    );
    assert_eq!(
        code(&with(&req("a", "l", 1), "extra", 1i64.into())),
        Code::UnknownField
    );
    reserve(&s, &req("a", "l", 1));
    assert_eq!(
        code(&with(&req("b", "l", 1), "limit_inclusive", 5i64.into())),
        Code::BudgetLimitMismatch
    );
    let pinned = MemoryStore::new(Scope::new("t", Some("elsewhere")).unwrap());
    let e = budget::reserve(&pinned, json::to_string(&req("a", "l", 1)).as_bytes()).unwrap_err();
    assert_eq!(e.code, Code::OutOfScope);
    assert!(budget::grant_epoch(&s, "bad id", "l").is_err());
    assert!(budget::state(&s, "bad id").is_err());
    assert_eq!(
        budget::reserve(&s, b"\xff").unwrap_err().code,
        Code::InvalidJson
    );
}

#[test]
fn a_failed_ledger_transaction_leaves_nothing_behind() {
    each_store("budget-rollback", |s| {
        // Occupy the decision event the reservation would write: the transaction must fail and
        // roll back every write it made (ledger row, lease, reservation, audit entry).
        let id = budget::decision_id("tenant-a", "*", "guide-17", "a1");
        let key = EventKey {
            schema_major: 1,
            producer: "fixture-runtime".into(),
            event_id: id,
        };
        s.import(&key, &"0".repeat(64), "{}").unwrap();
        let e =
            budget::reserve(s, json::to_string(&req("a1", "lease-1", 1)).as_bytes()).unwrap_err();
        assert_eq!(e.code, Code::StoreFailure);
        let st = budget::state(s, "guide-17").unwrap();
        for part in ["ledgers", "reservations", "events"] {
            assert!(
                st.get(part).unwrap().as_array().unwrap().is_empty(),
                "{part}"
            );
        }
        assert_eq!(s.events().unwrap().len(), 1);
    });
}

#[test]
fn ledger_migration_is_applied_on_first_use_only() {
    let dir = tmpdir("budget-migrate");
    let path = dir.join("m.db");
    let version = || -> String {
        let c = rusqlite::Connection::open(&path).unwrap();
        c.query_row(
            "SELECT value FROM dhrithi_meta WHERE key = 'format_version'",
            [],
            |r| r.get(0),
        )
        .unwrap()
    };
    SqliteStore::open(&path, scope()).unwrap();
    assert_eq!(version(), "1");
    let s = SqliteStore::open(&path, scope()).unwrap();
    reserve(&s, &req("a1", "lease-1", 1));
    // the first ledger call applies every pending migration (budget tables and binding runs)
    assert_eq!(
        version(),
        dhrithi_core::store::sqlite::FORMAT_VERSION.to_string()
    );
    drop(s);
    let s = SqliteStore::open(&path, scope()).unwrap();
    assert_eq!(used(&s), 1, "the ledger survives a restart");
}

/// Eight threads open a new file at once and make the first ledger call together: the first open
/// and the pending migrations each run once under an immediate (write-locked) transaction, every call
/// succeeds, and exactly three of the eight reservations are admitted.
#[test]
fn concurrent_first_ledger_use_migrates_once() {
    for round in 0..20 {
        let path = tmpdir(&format!("budget-first-use-{round}")).join("m.db");
        let barrier = Arc::new(Barrier::new(8));
        let handles: Vec<_> = (0..8)
            .map(|i| {
                let (path, barrier) = (path.clone(), Arc::clone(&barrier));
                std::thread::spawn(move || {
                    barrier.wait();
                    let s = SqliteStore::open(&path, scope()).unwrap();
                    reserve(&s, &req(&format!("k{i}"), &format!("lease-{i}"), 1)).status
                })
            })
            .collect();
        let statuses: Vec<ReserveStatus> = handles.into_iter().map(|h| h.join().unwrap()).collect();
        let admitted = statuses
            .iter()
            .filter(|s| **s == ReserveStatus::Admitted)
            .count();
        assert_eq!(admitted, 3, "round {round}: {statuses:?}");
        let c = rusqlite::Connection::open(&path).unwrap();
        let v: String = c
            .query_row(
                "SELECT value FROM dhrithi_meta WHERE key = 'format_version'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(v, dhrithi_core::store::sqlite::FORMAT_VERSION.to_string());
    }
}
