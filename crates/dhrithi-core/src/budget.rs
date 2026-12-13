//! Root-run budget ledger (`DHR-BUDGET`): atomic reservation before dispatch, retry-key
//! idempotence, identity conflicts, settlement and worker fencing.
//!
//! Every operation runs inside one store transaction ([`EvidenceStore::with_ledger`]): the read of
//! the used count, the comparison against the inclusive ceiling, the reservation row, the
//! decision event and the audit entry commit together or not at all. Two workers racing for the
//! last slot therefore cannot both be admitted, in one process or across processes on one SQLite
//! file.
//!
//! Order inside [`reserve`]: the action key is looked up first (an identical normalized request
//! is a *replay* and returns the recorded decision with no new reservation; a different one is an
//! *identity conflict*), then the worker's fencing epoch is checked (a stale epoch is *fenced*),
//! then the inclusive admission `used + increment <= limit` decides, and the result is persisted.
//! A rejected reservation gets its own decision identifier and does not change the used count.
//!
//! Settlement ([`observe`]) follows the reserved-attempt rules: a dispatched attempt is consumed
//! whatever its outcome (a timeout keeps the attempt counted and stays the terminal observation;
//! a later, different observation is a *terminal conflict* and changes nothing); only a
//! reservation that was never dispatched can be released, which returns its slot. Other budget
//! units (deadlines, billable tokens, destination slots) are typed but not supported yet.
//!
//! What this does not prove: that a runtime calls [`reserve`] before every dispatch, or that a
//! released reservation was really never dispatched; the ledger holds atomicity inside the store.

use crate::admission;
use crate::error::{Code, Error, Issue, Result};
use crate::json::{self, obj, Limits, Value};
use crate::store::{
    EventKey, EvidenceStore, ImportStatus, LeaseRow, LedgerEvent, LedgerRow, LedgerTx,
    ReservationRow,
};
use crate::wire::{self, Fields};

/// Schema identifier of a reservation request.
pub const RESERVATION_SCHEMA: &str = "dhrithi.reservation/1";
/// Schema identifier of a settlement (observation) command.
pub const SETTLEMENT_SCHEMA: &str = "dhrithi.settlement/1";

/// Budget units. Only reserved attempts are supported in this release.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BudgetUnit {
    /// One slot per attempted action, reserved before dispatch (supported).
    ReservedAttempts,
    /// An absolute deadline inherited from the parent (not yet supported).
    DeadlineSeconds,
    /// An upper bound on billable tokens (not yet supported).
    BillableTokens,
    /// Rate or slots on a destination resource (not yet supported).
    DestinationSlots,
}

impl BudgetUnit {
    /// Every unit, in declaration order.
    pub const ALL: [BudgetUnit; 4] = [
        BudgetUnit::ReservedAttempts,
        BudgetUnit::DeadlineSeconds,
        BudgetUnit::BillableTokens,
        BudgetUnit::DestinationSlots,
    ];
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            BudgetUnit::ReservedAttempts => "reserved_attempts",
            BudgetUnit::DeadlineSeconds => "deadline_seconds",
            BudgetUnit::BillableTokens => "billable_tokens",
            BudgetUnit::DestinationSlots => "destination_slots",
        }
    }
    /// True when this release can settle the unit.
    pub fn supported(self) -> bool {
        matches!(self, BudgetUnit::ReservedAttempts)
    }
}

const UNIT_NAMES: [&str; 4] = [
    "reserved_attempts",
    "deadline_seconds",
    "billable_tokens",
    "destination_slots",
];

/// A validated reservation request.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Request {
    /// Producer of the decision.
    pub producer: String,
    /// Deployment.
    pub deployment_id: String,
    /// Subject.
    pub subject: String,
    /// Release.
    pub release_id: String,
    /// Bundle digest.
    pub bundle_sha256: String,
    /// Root run (the accounting scope).
    pub run_id: String,
    /// Trace (not part of the request identity).
    pub trace_id: String,
    /// Rule (the budget).
    pub rule_id: String,
    /// Governed operation.
    pub operation: String,
    /// Retry key of the attempted action.
    pub action_key: String,
    /// Action identifier.
    pub action_id: String,
    /// Lease (unit of work) holding the fencing epoch.
    pub lease_id: String,
    /// Fencing epoch of the writer.
    pub epoch: u64,
    /// Worker (attribution only).
    pub worker_id: String,
    /// Requested increment.
    pub requested_increment: u64,
    /// Inclusive ceiling.
    pub limit_inclusive: u64,
    /// Request time (not part of the request identity).
    pub time: String,
    /// The canonical normalized request (the identity a retry must repeat).
    pub normalized: String,
    /// SHA-256 of `normalized`.
    pub request_sha256: String,
}

const REQUEST_FIELDS: &[&str] = &[
    "schema",
    "producer",
    "deployment_id",
    "subject",
    "release_id",
    "bundle_sha256",
    "run_id",
    "trace_id",
    "rule_id",
    "operation",
    "scope",
    "unit",
    "enforcement_point",
    "action_key",
    "action_id",
    "lease_id",
    "epoch",
    "worker_id",
    "requested_increment",
    "limit_inclusive",
    "time",
];

/// Fields of a request that a retransmission may change without changing the request's identity:
/// the trace, the time, and who sends it (lease, epoch, worker).
pub const NON_IDENTITY_FIELDS: [&str; 5] = ["trace_id", "time", "lease_id", "epoch", "worker_id"];

fn finish<T>(schema: &str, out: Option<T>, issues: Vec<Issue>) -> Result<T> {
    match out {
        Some(v) if issues.is_empty() => Ok(v),
        _ => Err(Error::from_issues(
            format!("not a valid {schema} record"),
            issues,
        )),
    }
}

/// Validate a reservation request (closed `dhrithi.reservation/1`).
pub fn request(v: &Value) -> Result<Request> {
    if let Some(issue) = wire::check_major(v, RESERVATION_SCHEMA, "$") {
        return Err(Error::from_issues(
            "unsupported reservation schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, "$", REQUEST_FIELDS, &mut is)?;
        let s = |k: &str, is: &mut Vec<Issue>| f.ident(k, is).map(str::to_owned);
        let producer = s("producer", &mut is);
        let deployment_id = s("deployment_id", &mut is);
        let subject = s("subject", &mut is);
        let release_id = s("release_id", &mut is);
        let digest = f.digest("bundle_sha256", &mut is).map(str::to_owned);
        let run_id = s("run_id", &mut is);
        let trace_id = s("trace_id", &mut is);
        let rule_id = s("rule_id", &mut is);
        let operation = s("operation", &mut is);
        let _scope = f.one_of("scope", &["root_run"], &mut is);
        let unit = f.one_of("unit", &UNIT_NAMES, &mut is);
        let _point = f.one_of("enforcement_point", &["before_dispatch"], &mut is);
        let action_key = s("action_key", &mut is);
        let action_id = s("action_id", &mut is);
        let lease_id = s("lease_id", &mut is);
        let epoch = f.int("epoch", 1, &mut is);
        let worker_id = s("worker_id", &mut is);
        let increment = f.int("requested_increment", 1, &mut is);
        let limit = f.int("limit_inclusive", 0, &mut is);
        let time = f.time("time", &mut is).map(str::to_owned);
        if let Some(u) = unit {
            if u != BudgetUnit::ReservedAttempts.as_str() {
                is.push(Issue::new(
                    Code::UnsupportedBudgetUnit,
                    "$.unit",
                    format!(
                        "budget unit {u:?} is typed but not supported in this release; only \
                         reserved_attempts can be reserved and settled"
                    ),
                ));
            }
        }
        // The normalized request: every field except those a retransmission may change.
        let normalized = match v {
            Value::Object(m) => Value::Object(
                m.iter()
                    .filter(|(k, _)| !NON_IDENTITY_FIELDS.contains(&k.as_str()))
                    .map(|(k, v)| (k.clone(), v.clone()))
                    .collect(),
            ),
            _ => Value::Null,
        };
        let normalized = json::to_string(&normalized);
        let request_sha256 = json::sha256_hex(normalized.as_bytes());
        Some(Request {
            producer: producer?,
            deployment_id: deployment_id?,
            subject: subject?,
            release_id: release_id?,
            bundle_sha256: digest?,
            run_id: run_id?,
            trace_id: trace_id?,
            rule_id: rule_id?,
            operation: operation?,
            action_key: action_key?,
            action_id: action_id?,
            lease_id: lease_id?,
            epoch: epoch?,
            worker_id: worker_id?,
            requested_increment: increment?,
            limit_inclusive: limit?,
            time: time?,
            normalized,
            request_sha256,
        })
    })();
    finish(RESERVATION_SCHEMA, out, is)
}

/// Reservation status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReserveStatus {
    /// A new reservation: `used + increment <= limit`.
    Admitted,
    /// Rejected before dispatch: the ceiling is exhausted; the used count is unchanged.
    Rejected,
    /// The action key was decided before with an identical normalized request: the recorded
    /// decision is returned and nothing new is reserved.
    Replay,
    /// The action key was decided before with a different normalized request: refused.
    IdentityConflict,
    /// The writer's epoch is lower than the lease's highest epoch: refused.
    Fenced,
}

impl ReserveStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            ReserveStatus::Admitted => "admitted",
            ReserveStatus::Rejected => "rejected",
            ReserveStatus::Replay => "replay",
            ReserveStatus::IdentityConflict => "identity_conflict",
            ReserveStatus::Fenced => "fenced",
        }
    }
}

/// The outcome of [`reserve`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReserveOutcome {
    /// Status.
    pub status: ReserveStatus,
    /// Whether the action is admitted (for a replay, the recorded answer); None when refused.
    pub admitted: Option<bool>,
    /// True only when this call created a reservation that counts against the ceiling.
    pub new_reservation: bool,
    /// The decision identifier (the decision event's `event_id`); None when refused.
    pub decision_id: Option<String>,
    /// Used count before the decision (recorded value for a replay).
    pub used_before: Option<u64>,
    /// Used count right after the decision (recorded value for a replay).
    pub used_after: Option<u64>,
    /// The ledger's used count now.
    pub used: Option<u64>,
    /// The ledger's inclusive ceiling.
    pub limit_inclusive: Option<u64>,
    /// Reservation state now (`reserved`, `rejected`, `dispatched`, `settled`, `released`).
    pub state: Option<String>,
    /// Terminal observation, once settled.
    pub terminal: Option<String>,
    /// The `dhrithi.decision/1` record (canonical text); None when refused.
    pub decision: Option<String>,
    /// SHA-256 of this request's normalized form.
    pub request_sha256: String,
    /// Why it was refused (`identity_conflict`, `stale_epoch`), when it was.
    pub reason: Option<String>,
    /// The audit entry number.
    pub audit_seq: i64,
}

impl ReserveOutcome {
    /// JSON form (the decision record embedded as an object).
    pub fn to_value(&self) -> Value {
        let decision = self
            .decision
            .as_deref()
            .and_then(|d| json::parse(d).ok())
            .unwrap_or(Value::Null);
        obj([
            ("status", self.status.as_str().into()),
            ("admitted", self.admitted.into()),
            ("new_reservation", self.new_reservation.into()),
            ("decision_id", self.decision_id.clone().into()),
            ("used_before", self.used_before.into()),
            ("used_after", self.used_after.into()),
            ("used", self.used.into()),
            ("limit_inclusive", self.limit_inclusive.into()),
            ("state", self.state.clone().into()),
            ("terminal", self.terminal.clone().into()),
            ("decision", decision),
            ("request_sha256", self.request_sha256.clone().into()),
            ("reason", self.reason.clone().into()),
            ("audit_seq", self.audit_seq.into()),
        ])
    }
}

/// The decision identifier for an action key: stable, so a replay finds the same one, and
/// distinct for every action key (a rejected reservation has its own).
pub fn decision_id(tenant: &str, deployment_scope: &str, run_id: &str, action_key: &str) -> String {
    let material = json::to_string(&Value::Array(vec![
        tenant.into(),
        deployment_scope.into(),
        run_id.into(),
        action_key.into(),
    ]));
    let h = json::sha256_hex(material.as_bytes());
    format!("rsv-{}", &h[..32])
}

fn decision_record(r: &Request, id: &str, current: u64, action: admission::Action) -> Value {
    obj([
        ("schema", wire::DECISION_SCHEMA.into()),
        ("producer", r.producer.clone().into()),
        ("deployment_id", r.deployment_id.clone().into()),
        ("subject", r.subject.clone().into()),
        ("release_id", r.release_id.clone().into()),
        ("bundle_sha256", r.bundle_sha256.clone().into()),
        ("event_id", id.into()),
        ("run_id", r.run_id.clone().into()),
        ("trace_id", r.trace_id.clone().into()),
        ("rule_id", r.rule_id.clone().into()),
        ("time", r.time.clone().into()),
        ("action_id", r.action_id.clone().into()),
        ("operation", r.operation.clone().into()),
        ("scope", "root_run".into()),
        ("unit", "reserved_attempts".into()),
        ("enforcement_point", "before_dispatch".into()),
        ("current", current.into()),
        ("requested_increment", r.requested_increment.into()),
        ("limit_inclusive", r.limit_inclusive.into()),
        ("action", action.as_str().into()),
    ])
}

#[allow(clippy::too_many_arguments)]
fn audit(
    tx: &mut dyn LedgerTx,
    run_id: &str,
    action_key: Option<&str>,
    op: &str,
    status: &str,
    lease_id: &str,
    epoch: u64,
    sha: Option<&str>,
    detail: String,
) -> Result<i64> {
    tx.log(&LedgerEvent {
        seq: 0,
        run_id: run_id.to_owned(),
        action_key: action_key.map(str::to_owned),
        op: op.to_owned(),
        status: status.to_owned(),
        lease_id: lease_id.to_owned(),
        epoch,
        request_sha256: sha.map(str::to_owned),
        detail,
    })
}

/// Check the writer's epoch against the lease and raise the lease to it. `Some(highest)` when the
/// writer is stale.
fn fence(tx: &mut dyn LedgerTx, run_id: &str, lease_id: &str, epoch: u64) -> Result<Option<u64>> {
    match tx.lease_epoch(run_id, lease_id)? {
        Some(highest) if epoch < highest => Ok(Some(highest)),
        Some(highest) if epoch == highest => Ok(None),
        _ => {
            tx.put_lease(&LeaseRow {
                run_id: run_id.to_owned(),
                lease_id: lease_id.to_owned(),
                epoch,
            })?;
            Ok(None)
        }
    }
}

fn refused(
    status: ReserveStatus,
    r: &Request,
    ledger: Option<&LedgerRow>,
    reason: &str,
    audit_seq: i64,
) -> ReserveOutcome {
    ReserveOutcome {
        status,
        admitted: None,
        new_reservation: false,
        decision_id: None,
        used_before: None,
        used_after: None,
        used: ledger.map(|l| l.used),
        limit_inclusive: ledger.map(|l| l.limit_inclusive),
        state: None,
        terminal: None,
        decision: None,
        request_sha256: r.request_sha256.clone(),
        reason: Some(reason.to_owned()),
        audit_seq,
    }
}

/// Reserve against the root-run ledger. `request` is the JSON text of a `dhrithi.reservation/1`.
pub fn reserve(store: &dyn EvidenceStore, request_text: &[u8]) -> Result<ReserveOutcome> {
    let text = std::str::from_utf8(request_text)
        .map_err(|_| Error::at(Code::InvalidJson, "$", "document is not UTF-8"))?;
    let r = request(&json::parse_with(text, Limits::RECORD)?)?;
    let scope = store.scope().clone();
    if let Some(pinned) = &scope.deployment_id {
        if &r.deployment_id != pinned {
            return Err(Error::at(
                Code::OutOfScope,
                "$.deployment_id",
                format!(
                    "request deployment {:?} is outside the store scope {pinned:?}",
                    r.deployment_id
                ),
            ));
        }
    }
    let id = decision_id(
        &scope.tenant,
        scope.deployment_scope(),
        &r.run_id,
        &r.action_key,
    );
    let mut out: Option<ReserveOutcome> = None;
    store.with_ledger(&mut |tx| {
        let ledger = tx.ledger(&r.run_id, &r.rule_id)?;
        // 1. The action key: replay or identity conflict.
        if let Some(prior) = tx.reservation(&r.run_id, &r.action_key)? {
            if prior.request_sha256 == r.request_sha256 {
                let seq = audit(
                    tx,
                    &r.run_id,
                    Some(&r.action_key),
                    "reserve",
                    "replay",
                    &r.lease_id,
                    r.epoch,
                    Some(&r.request_sha256),
                    format!("returned decision {}", prior.decision_id),
                )?;
                let ledger = tx.ledger(&prior.run_id, &prior.rule_id)?;
                out = Some(ReserveOutcome {
                    status: ReserveStatus::Replay,
                    admitted: Some(prior.admitted),
                    new_reservation: false,
                    decision_id: Some(prior.decision_id.clone()),
                    used_before: Some(prior.current),
                    used_after: Some(if prior.admitted {
                        prior.current + prior.increment
                    } else {
                        prior.current
                    }),
                    used: ledger.as_ref().map(|l| l.used),
                    limit_inclusive: Some(prior.limit_inclusive),
                    state: Some(prior.state.clone()),
                    terminal: prior.terminal.clone(),
                    decision: Some(prior.decision.clone()),
                    request_sha256: r.request_sha256.clone(),
                    reason: None,
                    audit_seq: seq,
                });
            } else {
                let seq = audit(
                    tx,
                    &r.run_id,
                    Some(&r.action_key),
                    "reserve",
                    "identity_conflict",
                    &r.lease_id,
                    r.epoch,
                    Some(&r.request_sha256),
                    format!(
                        "action key already holds request {} (decision {})",
                        prior.request_sha256, prior.decision_id
                    ),
                )?;
                out = Some(refused(
                    ReserveStatus::IdentityConflict,
                    &r,
                    ledger.as_ref(),
                    "identity_conflict",
                    seq,
                ));
            }
            return Ok(());
        }
        // 2. Fencing: a stale writer cannot reserve.
        if let Some(highest) = fence(tx, &r.run_id, &r.lease_id, r.epoch)? {
            let seq = audit(
                tx,
                &r.run_id,
                Some(&r.action_key),
                "reserve",
                "fenced",
                &r.lease_id,
                r.epoch,
                Some(&r.request_sha256),
                format!("epoch {} is below the lease's epoch {highest}", r.epoch),
            )?;
            out = Some(refused(
                ReserveStatus::Fenced,
                &r,
                ledger.as_ref(),
                "stale_epoch",
                seq,
            ));
            return Ok(());
        }
        // 3. Admission against the inclusive ceiling, persisted in the same transaction.
        let mut row = match ledger {
            Some(l) if l.limit_inclusive != r.limit_inclusive => {
                return Err(Error::at(
                    Code::BudgetLimitMismatch,
                    "$.limit_inclusive",
                    format!(
                        "the ledger for run {:?} and rule {:?} has the inclusive limit {}, not {}",
                        r.run_id, r.rule_id, l.limit_inclusive, r.limit_inclusive
                    ),
                ))
            }
            Some(l) => l,
            None => LedgerRow {
                run_id: r.run_id.clone(),
                rule_id: r.rule_id.clone(),
                unit: BudgetUnit::ReservedAttempts.as_str().to_owned(),
                limit_inclusive: r.limit_inclusive,
                used: 0,
            },
        };
        let current = row.used;
        let action = admission::action_for(current, r.requested_increment, r.limit_inclusive);
        let admitted = action == admission::Action::AdmitBeforeDispatch;
        let decision = decision_record(&r, &id, current, action);
        // The record is a valid dhrithi.decision/1 by construction; check it anyway.
        wire::decision(&decision, "$.decision")?;
        let canonical = json::to_string(&decision);
        let digest = json::sha256_hex(canonical.as_bytes());
        let key = EventKey {
            schema_major: 1,
            producer: r.producer.clone(),
            event_id: id.clone(),
        };
        let imported = tx.import(&key, &digest, &canonical)?;
        if imported.status != ImportStatus::Accepted {
            return Err(Error::at(
                Code::StoreFailure,
                "$",
                format!(
                    "decision event {id:?} of producer {:?} already exists in the store",
                    r.producer
                ),
            ));
        }
        if admitted {
            row.used = current + r.requested_increment;
        }
        tx.put_ledger(&row)?;
        let state = if admitted { "reserved" } else { "rejected" };
        tx.insert_reservation(&ReservationRow {
            seq: 0,
            run_id: r.run_id.clone(),
            rule_id: r.rule_id.clone(),
            action_key: r.action_key.clone(),
            request_sha256: r.request_sha256.clone(),
            decision_id: id.clone(),
            admitted,
            current,
            increment: r.requested_increment,
            limit_inclusive: r.limit_inclusive,
            state: state.to_owned(),
            terminal: None,
            lease_id: r.lease_id.clone(),
            epoch: r.epoch,
            worker_id: r.worker_id.clone(),
            request: r.normalized.clone(),
            decision: canonical.clone(),
        })?;
        let status = if admitted {
            ReserveStatus::Admitted
        } else {
            ReserveStatus::Rejected
        };
        let seq = audit(
            tx,
            &r.run_id,
            Some(&r.action_key),
            "reserve",
            status.as_str(),
            &r.lease_id,
            r.epoch,
            Some(&r.request_sha256),
            format!(
                "used {current} + {} against inclusive {}",
                r.requested_increment, r.limit_inclusive
            ),
        )?;
        out = Some(ReserveOutcome {
            status,
            admitted: Some(admitted),
            new_reservation: admitted,
            decision_id: Some(id.clone()),
            used_before: Some(current),
            used_after: Some(row.used),
            used: Some(row.used),
            limit_inclusive: Some(row.limit_inclusive),
            state: Some(state.to_owned()),
            terminal: None,
            decision: Some(canonical),
            request_sha256: r.request_sha256.clone(),
            reason: None,
            audit_seq: seq,
        });
        Ok(())
    })?;
    out.ok_or_else(|| {
        Error::at(
            Code::StoreFailure,
            "$",
            "ledger transaction produced no outcome",
        )
    })
}

/// A settlement command (closed `dhrithi.settlement/1`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Settlement {
    /// Root run.
    pub run_id: String,
    /// Action key of the reservation.
    pub action_key: String,
    /// Lease of the writer.
    pub lease_id: String,
    /// Epoch of the writer.
    pub epoch: u64,
    /// `dispatched`, `succeeded`, `failed`, `timeout` or `released`.
    pub observation: String,
    /// Observation time.
    pub time: String,
    /// SHA-256 of the canonical command.
    pub sha256: String,
}

const SETTLEMENT_FIELDS: &[&str] = &[
    "schema",
    "run_id",
    "action_key",
    "lease_id",
    "epoch",
    "observation",
    "time",
];

/// Observations a settlement can carry.
pub const OBSERVATIONS: [&str; 5] = ["dispatched", "succeeded", "failed", "timeout", "released"];

/// Validate a settlement command.
pub fn settlement(v: &Value) -> Result<Settlement> {
    if let Some(issue) = wire::check_major(v, SETTLEMENT_SCHEMA, "$") {
        return Err(Error::from_issues(
            "unsupported settlement schema",
            vec![issue],
        ));
    }
    let mut is = Vec::new();
    let out = (|| {
        let f = Fields::open(v, "$", SETTLEMENT_FIELDS, &mut is)?;
        let run_id = f.ident("run_id", &mut is).map(str::to_owned);
        let action_key = f.ident("action_key", &mut is).map(str::to_owned);
        let lease_id = f.ident("lease_id", &mut is).map(str::to_owned);
        let epoch = f.int("epoch", 1, &mut is);
        let observation = f.one_of("observation", &OBSERVATIONS, &mut is);
        let time = f.time("time", &mut is).map(str::to_owned);
        Some(Settlement {
            run_id: run_id?,
            action_key: action_key?,
            lease_id: lease_id?,
            epoch: epoch?,
            observation: observation?.to_owned(),
            time: time?,
            sha256: json::content_digest(v).ok()?,
        })
    })();
    finish(SETTLEMENT_SCHEMA, out, is)
}

/// Observation status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ObserveStatus {
    /// The observation changed the reservation's state.
    Recorded,
    /// The same observation was already recorded; nothing changed.
    Duplicate,
    /// A different terminal observation was already recorded; the first is kept.
    TerminalConflict,
    /// The observation does not apply in the reservation's state (nothing changed).
    InvalidState,
    /// The writer's epoch or lease is stale: refused.
    Fenced,
    /// No reservation holds this action key.
    UnknownAction,
}

impl ObserveStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            ObserveStatus::Recorded => "recorded",
            ObserveStatus::Duplicate => "duplicate",
            ObserveStatus::TerminalConflict => "terminal_conflict",
            ObserveStatus::InvalidState => "invalid_state",
            ObserveStatus::Fenced => "fenced",
            ObserveStatus::UnknownAction => "unknown_action",
        }
    }
}

/// The outcome of [`observe`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObserveOutcome {
    /// Status.
    pub status: ObserveStatus,
    /// Reservation state after the call (None for an unknown action).
    pub state: Option<String>,
    /// Terminal observation after the call.
    pub terminal: Option<String>,
    /// The ledger's used count after the call.
    pub used: Option<u64>,
    /// True when this call returned a slot (release of a never-dispatched reservation).
    pub refunded: bool,
    /// Why nothing changed, when nothing did.
    pub reason: Option<String>,
    /// The audit entry number.
    pub audit_seq: i64,
}

impl ObserveOutcome {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("status", self.status.as_str().into()),
            ("state", self.state.clone().into()),
            ("terminal", self.terminal.clone().into()),
            ("used", self.used.into()),
            ("refunded", self.refunded.into()),
            ("reason", self.reason.clone().into()),
            ("audit_seq", self.audit_seq.into()),
        ])
    }
}

/// Record a dispatch confirmation, a terminal observation or a release for a reservation.
pub fn observe(store: &dyn EvidenceStore, command_text: &[u8]) -> Result<ObserveOutcome> {
    let text = std::str::from_utf8(command_text)
        .map_err(|_| Error::at(Code::InvalidJson, "$", "document is not UTF-8"))?;
    let c = settlement(&json::parse_with(text, Limits::RECORD)?)?;
    let mut out: Option<ObserveOutcome> = None;
    store.with_ledger(&mut |tx| {
        let log = |tx: &mut dyn LedgerTx, status: ObserveStatus, detail: String| {
            audit(
                tx,
                &c.run_id,
                Some(&c.action_key),
                "observe",
                status.as_str(),
                &c.lease_id,
                c.epoch,
                Some(&c.sha256),
                format!("{}: {detail}", c.observation),
            )
        };
        let Some(mut res) = tx.reservation(&c.run_id, &c.action_key)? else {
            let seq = log(tx, ObserveStatus::UnknownAction, "no reservation".into())?;
            out = Some(ObserveOutcome {
                status: ObserveStatus::UnknownAction,
                state: None,
                terminal: None,
                used: None,
                refunded: false,
                reason: Some("unknown_action".into()),
                audit_seq: seq,
            });
            return Ok(());
        };
        let mut ledger = tx.ledger(&res.run_id, &res.rule_id)?;
        let unchanged = |status: ObserveStatus,
                         reason: &str,
                         res: &ReservationRow,
                         ledger: &Option<LedgerRow>,
                         seq: i64| ObserveOutcome {
            status,
            state: Some(res.state.clone()),
            terminal: res.terminal.clone(),
            used: ledger.as_ref().map(|l| l.used),
            refunded: false,
            reason: Some(reason.to_owned()),
            audit_seq: seq,
        };
        // Fencing: only the reservation's lease, at its highest epoch, may write.
        if c.lease_id != res.lease_id {
            let seq = log(
                tx,
                ObserveStatus::Fenced,
                format!("lease {:?} does not hold this reservation", c.lease_id),
            )?;
            out = Some(unchanged(
                ObserveStatus::Fenced,
                "lease_mismatch",
                &res,
                &ledger,
                seq,
            ));
            return Ok(());
        }
        if let Some(highest) = fence(tx, &c.run_id, &c.lease_id, c.epoch)? {
            let seq = log(
                tx,
                ObserveStatus::Fenced,
                format!("epoch {} is below the lease's epoch {highest}", c.epoch),
            )?;
            out = Some(unchanged(
                ObserveStatus::Fenced,
                "stale_epoch",
                &res,
                &ledger,
                seq,
            ));
            return Ok(());
        }
        let obs = c.observation.as_str();
        let (status, reason, refunded) = match (res.state.as_str(), obs) {
            ("rejected", _) => (ObserveStatus::InvalidState, Some("rejected"), false),
            ("reserved", "dispatched") => {
                res.state = "dispatched".into();
                (ObserveStatus::Recorded, None, false)
            }
            ("dispatched" | "settled", "dispatched") => {
                (ObserveStatus::Duplicate, Some("already_dispatched"), false)
            }
            ("reserved", "released") => {
                res.state = "released".into();
                if let Some(l) = ledger.as_mut() {
                    l.used = l.used.saturating_sub(res.increment);
                }
                (ObserveStatus::Recorded, None, true)
            }
            ("released", "released") => (ObserveStatus::Duplicate, Some("already_released"), false),
            ("dispatched" | "settled", "released") => (
                ObserveStatus::InvalidState,
                Some("dispatched_attempt_is_consumed"),
                false,
            ),
            ("released", _) => (ObserveStatus::InvalidState, Some("released"), false),
            ("reserved", _) => (ObserveStatus::InvalidState, Some("not_dispatched"), false),
            ("dispatched", terminal) => {
                // A dispatched attempt stays counted whatever its outcome (timeout included).
                res.state = "settled".into();
                res.terminal = Some(terminal.to_owned());
                (ObserveStatus::Recorded, None, false)
            }
            ("settled", terminal) if res.terminal.as_deref() == Some(terminal) => {
                (ObserveStatus::Duplicate, Some("already_settled"), false)
            }
            ("settled", _) => (
                ObserveStatus::TerminalConflict,
                Some("terminal_observation_kept"),
                false,
            ),
            (other, _) => (
                ObserveStatus::InvalidState,
                if other.is_empty() {
                    Some("unknown_state")
                } else {
                    Some("unexpected_state")
                },
                false,
            ),
        };
        if status == ObserveStatus::Recorded {
            res.epoch = c.epoch;
            tx.update_reservation(&res)?;
            if refunded {
                if let Some(l) = &ledger {
                    tx.put_ledger(l)?;
                }
            }
        }
        let seq = log(
            tx,
            status,
            format!(
                "state {} terminal {}",
                res.state,
                res.terminal.as_deref().unwrap_or("-")
            ),
        )?;
        out = Some(ObserveOutcome {
            status,
            state: Some(res.state.clone()),
            terminal: res.terminal.clone(),
            used: ledger.as_ref().map(|l| l.used),
            refunded,
            reason: reason.map(str::to_owned),
            audit_seq: seq,
        });
        Ok(())
    })?;
    out.ok_or_else(|| {
        Error::at(
            Code::StoreFailure,
            "$",
            "ledger transaction produced no outcome",
        )
    })
}

/// Grant the next fencing epoch of a lease (1 for a new lease). Every later write carrying a
/// lower epoch for this lease is fenced.
pub fn grant_epoch(store: &dyn EvidenceStore, run_id: &str, lease_id: &str) -> Result<u64> {
    for (field, v) in [("run_id", run_id), ("lease_id", lease_id)] {
        if !wire::is_identifier(v) {
            return Err(Error::at(
                Code::InvalidIdentifier,
                format!("$.{field}"),
                format!("{field} must be an identifier"),
            ));
        }
    }
    let mut granted = 0;
    store.with_ledger(&mut |tx| {
        let next = tx.lease_epoch(run_id, lease_id)?.unwrap_or(0) + 1;
        tx.put_lease(&LeaseRow {
            run_id: run_id.to_owned(),
            lease_id: lease_id.to_owned(),
            epoch: next,
        })?;
        audit(
            tx,
            run_id,
            None,
            "grant_epoch",
            "granted",
            lease_id,
            next,
            None,
            format!("epoch {next} granted"),
        )?;
        granted = next;
        Ok(())
    })?;
    Ok(granted)
}

/// The ledger rows, reservations and audit log of a run, as JSON.
pub fn state(store: &dyn EvidenceStore, run_id: &str) -> Result<Value> {
    if !wire::is_identifier(run_id) {
        return Err(Error::at(
            Code::InvalidIdentifier,
            "$.run_id",
            "run_id must be an identifier",
        ));
    }
    let mut out = Value::Null;
    store.with_ledger(&mut |tx| {
        let ledgers: Vec<Value> = tx
            .ledgers(run_id)?
            .iter()
            .map(LedgerRow::to_value)
            .collect();
        let reservations: Vec<Value> = tx
            .reservations(run_id)?
            .iter()
            .map(|r| {
                obj([
                    ("seq", r.seq.into()),
                    ("rule_id", r.rule_id.clone().into()),
                    ("action_key", r.action_key.clone().into()),
                    ("decision_id", r.decision_id.clone().into()),
                    ("admitted", r.admitted.into()),
                    ("current", r.current.into()),
                    ("increment", r.increment.into()),
                    ("limit_inclusive", r.limit_inclusive.into()),
                    ("state", r.state.clone().into()),
                    ("terminal", r.terminal.clone().into()),
                    ("lease_id", r.lease_id.clone().into()),
                    ("epoch", r.epoch.into()),
                    ("worker_id", r.worker_id.clone().into()),
                    ("request_sha256", r.request_sha256.clone().into()),
                ])
            })
            .collect();
        let events: Vec<Value> = tx
            .events(run_id)?
            .iter()
            .map(LedgerEvent::to_value)
            .collect();
        out = obj([
            ("run_id", run_id.into()),
            ("ledgers", Value::Array(ledgers)),
            ("reservations", Value::Array(reservations)),
            ("events", Value::Array(events)),
        ]);
        Ok(())
    })?;
    Ok(out)
}
