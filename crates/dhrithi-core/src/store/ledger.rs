//! Storage rows and the transaction interface of the root-run budget ledger (`DHR-BUDGET`).
//!
//! The ledger's rules live in [`crate::budget`]; a store only provides [`LedgerTx`], a set of
//! reads and writes that run inside one atomic transaction (one SQLite `BEGIN IMMEDIATE`
//! transaction, or one lock of the in-memory state). Every row is scoped to the store handle's
//! tenant and deployment scope.

use super::{EventKey, Imported};
use crate::error::Result;
use crate::json::{obj, Value};

/// The budget of one rule for one root run.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LedgerRow {
    /// Root run.
    pub run_id: String,
    /// The rule (budget) identifier.
    pub rule_id: String,
    /// Budget unit (`reserved_attempts` in this release).
    pub unit: String,
    /// Inclusive ceiling, fixed by the first reservation.
    pub limit_inclusive: u64,
    /// Reserved attempts that count against the ceiling.
    pub used: u64,
}

impl LedgerRow {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("run_id", self.run_id.clone().into()),
            ("rule_id", self.rule_id.clone().into()),
            ("unit", self.unit.clone().into()),
            ("limit_inclusive", self.limit_inclusive.into()),
            ("used", self.used.into()),
        ])
    }
}

/// The highest fencing epoch seen or granted for one lease of a root run.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LeaseRow {
    /// Root run.
    pub run_id: String,
    /// Lease (unit of work) identifier.
    pub lease_id: String,
    /// Highest epoch; a write carrying a lower one is fenced.
    pub epoch: u64,
}

/// One reservation request and its decision, keyed by `(run_id, action_key)`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReservationRow {
    /// Store-assigned number.
    pub seq: i64,
    /// Root run.
    pub run_id: String,
    /// Rule (budget).
    pub rule_id: String,
    /// The retry key of the attempted action.
    pub action_key: String,
    /// SHA-256 of the canonical normalized request.
    pub request_sha256: String,
    /// The decision identifier (also the decision event's `event_id`).
    pub decision_id: String,
    /// True when admitted.
    pub admitted: bool,
    /// Used count before the request.
    pub current: u64,
    /// Requested increment.
    pub increment: u64,
    /// The ledger's inclusive ceiling at decision time.
    pub limit_inclusive: u64,
    /// `rejected`, `reserved`, `dispatched`, `settled` or `released`.
    pub state: String,
    /// Terminal observation (`succeeded`, `failed`, `timeout`) once settled.
    pub terminal: Option<String>,
    /// Lease that made the reservation.
    pub lease_id: String,
    /// Epoch of the last accepted write for this reservation.
    pub epoch: u64,
    /// Worker that made the reservation (attribution only).
    pub worker_id: String,
    /// Canonical normalized request.
    pub request: String,
    /// Canonical `dhrithi.decision/1` record.
    pub decision: String,
}

/// One entry of the ledger's audit log: every operation, including the refused ones.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LedgerEvent {
    /// Store-assigned number (0 before it is stored).
    pub seq: i64,
    /// Root run.
    pub run_id: String,
    /// Action key, when the operation names one.
    pub action_key: Option<String>,
    /// `reserve`, `observe` or `grant_epoch`.
    pub op: String,
    /// The operation's status.
    pub status: String,
    /// Lease.
    pub lease_id: String,
    /// Epoch carried by the operation.
    pub epoch: u64,
    /// Digest of the request or command, when there is one.
    pub request_sha256: Option<String>,
    /// Free-text detail (never a payload).
    pub detail: String,
}

impl LedgerEvent {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("seq", self.seq.into()),
            ("run_id", self.run_id.clone().into()),
            ("action_key", self.action_key.clone().into()),
            ("op", self.op.clone().into()),
            ("status", self.status.clone().into()),
            ("lease_id", self.lease_id.clone().into()),
            ("epoch", self.epoch.into()),
            ("request_sha256", self.request_sha256.clone().into()),
            ("detail", self.detail.clone().into()),
        ])
    }
}

/// Reads and writes of the ledger inside one transaction, scoped to the handle.
pub trait LedgerTx {
    /// The ledger row for a run and rule.
    fn ledger(&mut self, run_id: &str, rule_id: &str) -> Result<Option<LedgerRow>>;
    /// Insert or replace a ledger row.
    fn put_ledger(&mut self, row: &LedgerRow) -> Result<()>;
    /// The highest epoch of a lease.
    fn lease_epoch(&mut self, run_id: &str, lease_id: &str) -> Result<Option<u64>>;
    /// Set the highest epoch of a lease.
    fn put_lease(&mut self, row: &LeaseRow) -> Result<()>;
    /// The reservation for an action key.
    fn reservation(&mut self, run_id: &str, action_key: &str) -> Result<Option<ReservationRow>>;
    /// Insert a reservation; returns its number.
    fn insert_reservation(&mut self, row: &ReservationRow) -> Result<i64>;
    /// Update a reservation's state, terminal observation and epoch.
    fn update_reservation(&mut self, row: &ReservationRow) -> Result<()>;
    /// Append to the audit log; returns the entry's number.
    fn log(&mut self, event: &LedgerEvent) -> Result<i64>;
    /// Import a decision event into the evidence store in the same transaction.
    fn import(&mut self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported>;
    /// Every reservation of a run, by number.
    fn reservations(&mut self, run_id: &str) -> Result<Vec<ReservationRow>>;
    /// Every ledger row of a run, by rule.
    fn ledgers(&mut self, run_id: &str) -> Result<Vec<LedgerRow>>;
    /// The audit log of a run, by number.
    fn events(&mut self, run_id: &str) -> Result<Vec<LedgerEvent>>;
}
