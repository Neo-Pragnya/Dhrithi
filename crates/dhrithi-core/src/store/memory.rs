//! In-process evidence store. Holds the uniqueness boundary under one mutex; nothing survives
//! the process. Several handles with different scopes can share one [`MemoryStore::shared`] state.

use super::{
    classify, mode_mismatch, BatchDone, BatchOp, ConflictRecord, EventKey, EvidenceStore,
    ImportStatus, Imported, LeaseRow, LedgerEvent, LedgerRow, LedgerTx, Rejection, ReservationRow,
    RunRow, Scope, ScopeMode, StoredEvent,
};
use crate::error::{Code, Error, Result};
use std::collections::BTreeMap;
use std::sync::{Arc, Mutex, MutexGuard};

type NsKey = (String, String, EventKey);

/// Shared in-memory state.
#[derive(Debug, Default)]
pub struct MemoryState {
    next_sequence: i64,
    events: BTreeMap<NsKey, StoredEvent>,
    conflicts: Vec<ConflictRecord>,
    rejections: Vec<Rejection>,
    // budget ledger: keyed by (tenant, deployment scope, run, …)
    ledgers: BTreeMap<(String, String, String, String), LedgerRow>,
    leases: BTreeMap<(String, String, String, String), u64>,
    reservations: BTreeMap<(String, String, String, String), ReservationRow>,
    ledger_events: Vec<(String, String, LedgerEvent)>,
    next_reservation: i64,
    // capability-binding run results, keyed by (tenant, deployment scope, run)
    runs: BTreeMap<(String, String, String), RunRow>,
    // the scope mode of each tenant, recorded at its first write (see `ScopeMode`)
    modes: BTreeMap<String, ScopeMode>,
}

impl MemoryState {
    /// Refuse a handle whose mode differs from the tenant's recorded one.
    fn check_mode(&self, scope: &Scope) -> Result<()> {
        match self.modes.get(&scope.tenant) {
            Some(&m) if m != scope.mode() => Err(mode_mismatch(&scope.tenant, m, scope.mode())),
            _ => Ok(()),
        }
    }

    /// The write rule: refuse the other mode, record the handle's mode at the first write.
    fn claim_mode(&mut self, scope: &Scope) -> Result<()> {
        self.check_mode(scope)?;
        self.modes
            .entry(scope.tenant.clone())
            .or_insert_with(|| scope.mode());
        Ok(())
    }
}

/// An in-memory store handle.
#[derive(Debug, Clone)]
pub struct MemoryStore {
    scope: Scope,
    state: Arc<Mutex<MemoryState>>,
}

impl MemoryStore {
    /// A store with its own fresh state.
    pub fn new(scope: Scope) -> Self {
        MemoryStore {
            scope,
            state: Arc::default(),
        }
    }

    /// A handle with another scope over the same state.
    pub fn with_scope(&self, scope: Scope) -> Self {
        MemoryStore {
            scope,
            state: Arc::clone(&self.state),
        }
    }

    fn lock(&self) -> Result<MutexGuard<'_, MemoryState>> {
        self.state
            .lock()
            .map_err(|_| Error::at(Code::StoreFailure, "$", "memory store lock poisoned"))
    }

    fn in_scope(&self, tenant: &str, deployment_scope: &str) -> bool {
        tenant == self.scope.tenant && deployment_scope == self.scope.deployment_scope()
    }
}

/// Import under the held lock (the classification and the write are one step).
fn import_locked(
    st: &mut MemoryState,
    scope: &Scope,
    key: &EventKey,
    payload_sha256: &str,
    payload: &str,
) -> Imported {
    let ns: NsKey = (
        scope.tenant.clone(),
        scope.deployment_scope().to_owned(),
        key.clone(),
    );
    let status = classify(st.events.get(&ns), payload_sha256);
    match status {
        ImportStatus::Accepted => {
            st.next_sequence += 1;
            let event = StoredEvent {
                sequence: st.next_sequence,
                tenant: ns.0.clone(),
                deployment_scope: ns.1.clone(),
                key: key.clone(),
                payload_sha256: payload_sha256.to_owned(),
                payload: payload.to_owned(),
            };
            st.events.insert(ns, event.clone());
            Imported {
                status,
                event,
                conflict: None,
                delivered_sha256: payload_sha256.to_owned(),
            }
        }
        ImportStatus::Duplicate => Imported {
            status,
            event: st.events[&ns].clone(),
            conflict: None,
            delivered_sha256: payload_sha256.to_owned(),
        },
        ImportStatus::Conflict => {
            let event = st.events[&ns].clone();
            let record = ConflictRecord {
                conflict_id: i64::try_from(st.conflicts.len()).unwrap_or(i64::MAX) + 1,
                original_sequence: event.sequence,
                tenant: event.tenant.clone(),
                deployment_scope: event.deployment_scope.clone(),
                key: key.clone(),
                original_sha256: event.payload_sha256.clone(),
                conflicting_sha256: payload_sha256.to_owned(),
                conflicting_payload: payload.to_owned(),
            };
            st.conflicts.push(record.clone());
            Imported {
                status,
                event,
                conflict: Some(record),
                delivered_sha256: payload_sha256.to_owned(),
            }
        }
    }
}

fn reject_locked(st: &mut MemoryState, mut rejection: Rejection) -> Rejection {
    rejection.rejection_id = i64::try_from(st.rejections.len()).unwrap_or(i64::MAX) + 1;
    st.rejections.push(rejection.clone());
    rejection
}

impl EvidenceStore for MemoryStore {
    fn scope(&self) -> &Scope {
        &self.scope
    }

    fn import(&self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported> {
        let mut st = self.lock()?;
        st.claim_mode(&self.scope)?;
        Ok(import_locked(
            &mut st,
            &self.scope,
            key,
            payload_sha256,
            payload,
        ))
    }

    fn reject(&self, rejection: Rejection) -> Result<Rejection> {
        let mut st = self.lock()?;
        st.claim_mode(&self.scope)?;
        Ok(reject_locked(&mut st, rejection))
    }

    fn get(&self, key: &EventKey) -> Result<Option<StoredEvent>> {
        let st = self.lock()?;
        st.check_mode(&self.scope)?;
        let ns = (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            key.clone(),
        );
        Ok(st.events.get(&ns).cloned())
    }

    fn events(&self) -> Result<Vec<StoredEvent>> {
        let st = self.lock()?;
        st.check_mode(&self.scope)?;
        let mut out: Vec<StoredEvent> = st
            .events
            .values()
            .filter(|e| self.in_scope(&e.tenant, &e.deployment_scope))
            .cloned()
            .collect();
        out.sort_by_key(|e| e.sequence);
        Ok(out)
    }

    fn conflicts(&self) -> Result<Vec<ConflictRecord>> {
        let st = self.lock()?;
        st.check_mode(&self.scope)?;
        Ok(st
            .conflicts
            .iter()
            .filter(|c| self.in_scope(&c.tenant, &c.deployment_scope))
            .cloned()
            .collect())
    }

    fn rejections(&self) -> Result<Vec<Rejection>> {
        let st = self.lock()?;
        st.check_mode(&self.scope)?;
        Ok(st
            .rejections
            .iter()
            .filter(|r| self.in_scope(&r.tenant, &r.deployment_scope))
            .cloned()
            .collect())
    }

    fn apply_batch(&self, ops: Vec<BatchOp>) -> Result<Vec<BatchDone>> {
        let mut st = self.lock()?;
        if !ops.is_empty() {
            st.claim_mode(&self.scope)?;
        }
        Ok(ops
            .into_iter()
            .map(|op| match op {
                BatchOp::Import {
                    key,
                    payload_sha256,
                    payload,
                } => BatchDone::Imported(import_locked(
                    &mut st,
                    &self.scope,
                    &key,
                    &payload_sha256,
                    &payload,
                )),
                BatchOp::Reject(r) => BatchDone::Rejected(reject_locked(&mut st, r)),
            })
            .collect())
    }

    fn with_ledger(&self, f: &mut dyn FnMut(&mut dyn LedgerTx) -> Result<()>) -> Result<()> {
        let mut st = self.lock()?;
        st.check_mode(&self.scope)?;
        let mut tx = MemoryTx {
            st: &mut st,
            scope: &self.scope,
            undo: Vec::new(),
        };
        let r = f(&mut tx);
        if r.is_err() {
            // Roll back every write of this transaction, newest first.
            let undo = std::mem::take(&mut tx.undo);
            for u in undo.into_iter().rev() {
                tx.revert(u);
            }
            return r;
        }
        let wrote = !tx.undo.is_empty();
        if wrote {
            st.claim_mode(&self.scope)?;
        }
        r
    }

    fn run_get(&self, run_id: &str) -> Result<Option<RunRow>> {
        let st = self.lock()?;
        st.check_mode(&self.scope)?;
        Ok(st.runs.get(&self.run_key(run_id)).cloned())
    }

    fn run_execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<String>,
    ) -> Result<(RunRow, bool)> {
        let mut st = self.lock()?;
        st.check_mode(&self.scope)?;
        let key = self.run_key(run_id);
        if let Some(row) = st.runs.get(&key) {
            return Ok((row.clone(), false));
        }
        let row = RunRow {
            request_sha256: request_sha256.to_owned(),
            result: compute()?,
        };
        st.claim_mode(&self.scope)?;
        st.runs.insert(key, row.clone());
        Ok((row, true))
    }
}

impl MemoryStore {
    fn run_key(&self, run_id: &str) -> (String, String, String) {
        (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            run_id.to_owned(),
        )
    }
}

type Key4 = (String, String, String, String);

/// One reversible write of a ledger transaction.
enum Undo {
    Ledger(Key4, Option<LedgerRow>),
    Lease(Key4, Option<u64>),
    Reservation(Key4, Option<ReservationRow>, i64),
    Log(usize),
    Import {
        next_sequence: i64,
        events: Option<(NsKey, Option<StoredEvent>)>,
        conflicts: usize,
    },
}

/// The ledger transaction over the locked in-memory state, with an undo journal.
struct MemoryTx<'a, 'b> {
    st: &'b mut MemoryState,
    scope: &'a Scope,
    undo: Vec<Undo>,
}

impl MemoryTx<'_, '_> {
    fn k(&self, a: &str, b: &str) -> Key4 {
        (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            a.to_owned(),
            b.to_owned(),
        )
    }
    fn mine(&self, tenant: &str, dep: &str) -> bool {
        tenant == self.scope.tenant && dep == self.scope.deployment_scope()
    }
    fn revert(&mut self, u: Undo) {
        fn restore<K: Ord, V>(m: &mut BTreeMap<K, V>, k: K, old: Option<V>) {
            match old {
                Some(v) => {
                    m.insert(k, v);
                }
                None => {
                    m.remove(&k);
                }
            }
        }
        match u {
            Undo::Ledger(k, old) => restore(&mut self.st.ledgers, k, old),
            Undo::Lease(k, old) => restore(&mut self.st.leases, k, old),
            Undo::Reservation(k, old, next) => {
                restore(&mut self.st.reservations, k, old);
                self.st.next_reservation = next;
            }
            Undo::Log(len) => self.st.ledger_events.truncate(len),
            Undo::Import {
                next_sequence,
                events,
                conflicts,
            } => {
                self.st.next_sequence = next_sequence;
                if let Some((k, old)) = events {
                    restore(&mut self.st.events, k, old);
                }
                self.st.conflicts.truncate(conflicts);
            }
        }
    }
}

impl LedgerTx for MemoryTx<'_, '_> {
    fn ledger(&mut self, run_id: &str, rule_id: &str) -> Result<Option<LedgerRow>> {
        Ok(self.st.ledgers.get(&self.k(run_id, rule_id)).cloned())
    }
    fn put_ledger(&mut self, row: &LedgerRow) -> Result<()> {
        let k = self.k(&row.run_id, &row.rule_id);
        let old = self.st.ledgers.insert(k.clone(), row.clone());
        self.undo.push(Undo::Ledger(k, old));
        Ok(())
    }
    fn lease_epoch(&mut self, run_id: &str, lease_id: &str) -> Result<Option<u64>> {
        Ok(self.st.leases.get(&self.k(run_id, lease_id)).copied())
    }
    fn put_lease(&mut self, row: &LeaseRow) -> Result<()> {
        let k = self.k(&row.run_id, &row.lease_id);
        let old = self.st.leases.insert(k.clone(), row.epoch);
        self.undo.push(Undo::Lease(k, old));
        Ok(())
    }
    fn reservation(&mut self, run_id: &str, action_key: &str) -> Result<Option<ReservationRow>> {
        Ok(self
            .st
            .reservations
            .get(&self.k(run_id, action_key))
            .cloned())
    }
    fn insert_reservation(&mut self, row: &ReservationRow) -> Result<i64> {
        let next = self.st.next_reservation;
        self.st.next_reservation += 1;
        let mut row = row.clone();
        row.seq = self.st.next_reservation;
        let seq = row.seq;
        let k = self.k(&row.run_id, &row.action_key);
        let old = self.st.reservations.insert(k.clone(), row);
        self.undo.push(Undo::Reservation(k, old, next));
        Ok(seq)
    }
    fn update_reservation(&mut self, row: &ReservationRow) -> Result<()> {
        let k = self.k(&row.run_id, &row.action_key);
        let old = self.st.reservations.insert(k.clone(), row.clone());
        let next = self.st.next_reservation;
        self.undo.push(Undo::Reservation(k, old, next));
        Ok(())
    }
    fn log(&mut self, event: &LedgerEvent) -> Result<i64> {
        self.undo.push(Undo::Log(self.st.ledger_events.len()));
        let mut e = event.clone();
        e.seq = i64::try_from(self.st.ledger_events.len()).unwrap_or(i64::MAX) + 1;
        let seq = e.seq;
        self.st.ledger_events.push((
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            e,
        ));
        Ok(seq)
    }
    fn import(&mut self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported> {
        let ns: NsKey = (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            key.clone(),
        );
        let undo = Undo::Import {
            next_sequence: self.st.next_sequence,
            events: Some((ns.clone(), self.st.events.get(&ns).cloned())),
            conflicts: self.st.conflicts.len(),
        };
        self.undo.push(undo);
        Ok(import_locked(
            self.st,
            self.scope,
            key,
            payload_sha256,
            payload,
        ))
    }
    fn reservations(&mut self, run_id: &str) -> Result<Vec<ReservationRow>> {
        let mut out: Vec<ReservationRow> = self
            .st
            .reservations
            .iter()
            .filter(|(k, _)| self.mine(&k.0, &k.1) && k.2 == run_id)
            .map(|(_, v)| v.clone())
            .collect();
        out.sort_by_key(|r| r.seq);
        Ok(out)
    }
    fn ledgers(&mut self, run_id: &str) -> Result<Vec<LedgerRow>> {
        Ok(self
            .st
            .ledgers
            .iter()
            .filter(|(k, _)| self.mine(&k.0, &k.1) && k.2 == run_id)
            .map(|(_, v)| v.clone())
            .collect())
    }
    fn events(&mut self, run_id: &str) -> Result<Vec<LedgerEvent>> {
        Ok(self
            .st
            .ledger_events
            .iter()
            .filter(|(t, d, e)| self.mine(t, d) && e.run_id == run_id)
            .map(|(_, _, e)| e.clone())
            .collect())
    }
}
