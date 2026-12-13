//! Evidence stores: the scoped, atomic uniqueness boundary for decision events.
//!
//! A store handle is opened for one [`Scope`] (a tenant, optionally pinned to one deployment).
//! The namespace of an event is `(tenant, deployment scope, schema major)`; within it the
//! redelivery key is `(producer, event_id)`. When the store is pinned to a deployment, events for
//! another deployment are rejected (`out_of_scope`); when it is not pinned, every deployment of the
//! tenant shares the namespace `*`, so a redelivery that changes `deployment_id` is a conflict.
//!
//! [`memory::MemoryStore`] keeps state in process. [`sqlite::SqliteStore`] persists it in an
//! embedded SQLite file with a unique index and an immediate transaction per import, so the
//! boundary holds across threads, processes and restarts. Later packets add their own tables
//! through the store's migration list without changing these.

pub mod memory;
pub mod sqlite;

use crate::error::{Code, Error, Result};
use crate::json::{obj, Value};
use crate::wire::is_identifier;

/// The isolation scope of a store handle.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Scope {
    /// Tenant identifier.
    pub tenant: String,
    /// Deployment the handle is pinned to; `None` accepts every deployment of the tenant.
    pub deployment_id: Option<String>,
}

impl Scope {
    /// Validate and build a scope.
    pub fn new(tenant: &str, deployment_id: Option<&str>) -> Result<Self> {
        if !is_identifier(tenant) {
            return Err(Error::at(
                Code::InvalidIdentifier,
                "$.tenant",
                "tenant must be an identifier",
            ));
        }
        if let Some(d) = deployment_id {
            if !is_identifier(d) {
                return Err(Error::at(
                    Code::InvalidIdentifier,
                    "$.deployment_id",
                    "deployment must be an identifier",
                ));
            }
        }
        Ok(Scope {
            tenant: tenant.to_owned(),
            deployment_id: deployment_id.map(str::to_owned),
        })
    }

    /// The deployment part of the namespace (`*` when not pinned).
    pub fn deployment_scope(&self) -> &str {
        self.deployment_id.as_deref().unwrap_or("*")
    }

    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("tenant", self.tenant.clone().into()),
            ("deployment_id", self.deployment_id.clone().into()),
        ])
    }

    /// Whether this handle is pinned to a deployment or unpinned.
    pub fn mode(&self) -> ScopeMode {
        if self.deployment_id.is_some() {
            ScopeMode::Pinned
        } else {
            ScopeMode::Unpinned
        }
    }
}

/// How a tenant is used in one store: every handle pinned to a deployment (each deployment its own
/// namespace) or every handle unpinned (one namespace for all deployments). A store records the
/// mode at the tenant's first write and refuses the other mode afterwards, so a pinned and an
/// unpinned handle never keep two views (two ledgers, two copies of an event) of one tenant.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ScopeMode {
    /// Handles name a deployment.
    Pinned,
    /// Handles name no deployment.
    Unpinned,
}

impl ScopeMode {
    /// Stored string.
    pub fn as_str(self) -> &'static str {
        match self {
            ScopeMode::Pinned => "pinned",
            ScopeMode::Unpinned => "unpinned",
        }
    }

    /// Parse a stored string.
    pub fn from_name(s: &str) -> Option<ScopeMode> {
        match s {
            "pinned" => Some(ScopeMode::Pinned),
            "unpinned" => Some(ScopeMode::Unpinned),
            _ => None,
        }
    }
}

/// The refusal for a handle whose mode differs from the tenant's recorded (or found) mode.
pub fn mode_mismatch(tenant: &str, recorded: ScopeMode, handle: ScopeMode) -> Error {
    Error::at(
        Code::StoreScopeModeMismatch,
        "$.deployment_id",
        format!(
            "tenant {tenant:?} is used {} in this store; this handle is {}. Open every handle of \
             the tenant {}",
            recorded.as_str(),
            handle.as_str(),
            match recorded {
                ScopeMode::Pinned => "with a deployment_id",
                ScopeMode::Unpinned => "without a deployment_id",
            }
        ),
    )
}

/// The refusal for a tenant whose data in an older file already holds both modes.
pub fn mode_mixed(tenant: &str) -> Error {
    Error::at(
        Code::StoreScopeModeMismatch,
        "$.tenant",
        format!(
            "tenant {tenant:?} has both pinned and unpinned data in this store (written before \
             the scope mode was recorded); writes are refused until it is resolved: export each \
             namespace with a read-only handle and re-import it into a new store in one mode"
        ),
    )
}

/// The redelivery key of one event inside a store handle's scope.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
pub struct EventKey {
    /// Schema major of the event (1 for `dhrithi.decision/1`).
    pub schema_major: i64,
    /// Producer.
    pub producer: String,
    /// Producer-scoped event identifier.
    pub event_id: String,
}

/// Import outcome status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ImportStatus {
    /// First delivery of the key; the payload is now the logical event.
    Accepted,
    /// Same key, same canonical digest; nothing changed.
    Duplicate,
    /// Same key, different content; the first payload is kept and a conflict record is written.
    Conflict,
}

impl ImportStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            ImportStatus::Accepted => "accepted",
            ImportStatus::Duplicate => "duplicate",
            ImportStatus::Conflict => "conflict",
        }
    }
}

/// A stored logical event (the receipt returned for accepted and duplicate deliveries).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StoredEvent {
    /// Store-assigned sequence number of the first accepted delivery.
    pub sequence: i64,
    /// Tenant.
    pub tenant: String,
    /// Deployment scope of the namespace (`*` when unpinned).
    pub deployment_scope: String,
    /// The key.
    pub key: EventKey,
    /// Canonical digest of the stored payload.
    pub payload_sha256: String,
    /// Canonical payload.
    pub payload: String,
}

impl StoredEvent {
    /// JSON form of the receipt (without the payload).
    pub fn receipt_value(&self) -> Value {
        obj([
            ("sequence", self.sequence.into()),
            ("tenant", self.tenant.clone().into()),
            ("deployment_scope", self.deployment_scope.clone().into()),
            ("schema_major", self.key.schema_major.into()),
            ("producer", self.key.producer.clone().into()),
            ("event_id", self.key.event_id.clone().into()),
            ("payload_sha256", self.payload_sha256.clone().into()),
        ])
    }
}

/// An attributable conflict record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ConflictRecord {
    /// Store-assigned conflict number.
    pub conflict_id: i64,
    /// Sequence of the original (kept) event.
    pub original_sequence: i64,
    /// Tenant.
    pub tenant: String,
    /// Deployment scope.
    pub deployment_scope: String,
    /// The key both deliveries share.
    pub key: EventKey,
    /// Digest of the original payload.
    pub original_sha256: String,
    /// Digest of the conflicting delivery.
    pub conflicting_sha256: String,
    /// Canonical conflicting payload, kept for investigation.
    pub conflicting_payload: String,
}

impl ConflictRecord {
    /// JSON form (without the payload).
    pub fn to_value(&self) -> Value {
        obj([
            ("conflict_id", self.conflict_id.into()),
            ("original_sequence", self.original_sequence.into()),
            ("tenant", self.tenant.clone().into()),
            ("deployment_scope", self.deployment_scope.clone().into()),
            ("schema_major", self.key.schema_major.into()),
            ("producer", self.key.producer.clone().into()),
            ("event_id", self.key.event_id.clone().into()),
            ("original_sha256", self.original_sha256.clone().into()),
            ("conflicting_sha256", self.conflicting_sha256.clone().into()),
        ])
    }
}

/// A rejected delivery: its reason code and the digest of the raw text, never the payload.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Rejection {
    /// Store-assigned rejection number (0 before it is stored).
    pub rejection_id: i64,
    /// Tenant.
    pub tenant: String,
    /// Deployment scope of the handle.
    pub deployment_scope: String,
    /// Leading reason code.
    pub code: String,
    /// Producer, when it could be read.
    pub producer: Option<String>,
    /// Event identifier, when it could be read.
    pub event_id: Option<String>,
    /// SHA-256 of the raw delivered text.
    pub raw_sha256: String,
    /// Message.
    pub message: String,
}

impl Rejection {
    /// JSON form.
    pub fn to_value(&self) -> Value {
        obj([
            ("rejection_id", self.rejection_id.into()),
            ("tenant", self.tenant.clone().into()),
            ("deployment_scope", self.deployment_scope.clone().into()),
            ("code", self.code.clone().into()),
            ("producer", self.producer.clone().into()),
            ("event_id", self.event_id.clone().into()),
            ("raw_sha256", self.raw_sha256.clone().into()),
            ("message", self.message.clone().into()),
        ])
    }
}

/// What an atomic import did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Imported {
    /// Status.
    pub status: ImportStatus,
    /// The logical event (the original for duplicate and conflict).
    pub event: StoredEvent,
    /// The conflict record written, for a conflict.
    pub conflict: Option<ConflictRecord>,
    /// Digest of this delivery.
    pub delivered_sha256: String,
}

impl Imported {
    /// JSON form of the import outcome.
    pub fn to_value(&self) -> Value {
        obj([
            ("status", self.status.as_str().into()),
            ("receipt", self.event.receipt_value()),
            ("delivered_sha256", self.delivered_sha256.clone().into()),
            (
                "conflict",
                self.conflict
                    .as_ref()
                    .map_or(Value::Null, ConflictRecord::to_value),
            ),
        ])
    }
}

/// A scoped evidence store.
///
/// `import` is the atomic uniqueness boundary: for one key, exactly one delivery is ever
/// `accepted`, however many threads or processes deliver it concurrently.
pub trait EvidenceStore: Send + Sync {
    /// The handle's scope.
    fn scope(&self) -> &Scope;
    /// Atomically insert the first delivery of `key`, or classify a redelivery.
    fn import(&self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported>;
    /// Record a rejected delivery; returns it with its assigned number.
    fn reject(&self, rejection: Rejection) -> Result<Rejection>;
    /// The logical event for a key in this scope.
    fn get(&self, key: &EventKey) -> Result<Option<StoredEvent>>;
    /// Every logical event in this scope, by sequence.
    fn events(&self) -> Result<Vec<StoredEvent>>;
    /// Every conflict record in this scope, by number.
    fn conflicts(&self) -> Result<Vec<ConflictRecord>>;
    /// Every rejection in this scope, by number.
    fn rejections(&self) -> Result<Vec<Rejection>>;

    /// Apply batch steps in order. The default runs them one by one; the memory and SQLite stores
    /// override it to run the whole batch under one lock / one transaction, so a later step sees
    /// an earlier one (a duplicate inside the batch is classified as a duplicate).
    fn apply_batch(&self, ops: Vec<BatchOp>) -> Result<Vec<BatchDone>> {
        ops.into_iter()
            .map(|op| match op {
                BatchOp::Import {
                    key,
                    payload_sha256,
                    payload,
                } => self
                    .import(&key, &payload_sha256, &payload)
                    .map(BatchDone::Imported),
                BatchOp::Reject(r) => self.reject(r).map(BatchDone::Rejected),
            })
            .collect()
    }

    /// Run `f` inside one atomic ledger transaction: every read and write `f` makes through the
    /// [`LedgerTx`] commits together when `f` returns `Ok`, and none does when it returns `Err`.
    fn with_ledger(&self, f: &mut dyn FnMut(&mut dyn LedgerTx) -> Result<()>) -> Result<()> {
        let _ = f;
        Err(ledger_unsupported())
    }

    /// The stored capability-binding result for `run_id` in this store's scope, without executing
    /// anything. A SQLite store that has never stored a run result answers `None` without
    /// migrating (a read never writes).
    fn run_get(&self, run_id: &str) -> Result<Option<RunRow>> {
        let _ = run_id;
        Err(runs_unsupported())
    }

    /// Return the stored run for `run_id`, or run `compute` (which returns the canonical result
    /// text), store its result and return it, atomically: concurrent callers in any thread or
    /// process execute at most once per run ID. The flag is true when this call executed. In
    /// SQLite this write applies any pending migrations in the same immediate transaction.
    fn run_execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<String>,
    ) -> Result<(RunRow, bool)> {
        let _ = (run_id, request_sha256, compute);
        Err(runs_unsupported())
    }
}

/// Classify a delivery against the existing logical event, if any.
pub(crate) fn classify(existing: Option<&StoredEvent>, digest: &str) -> ImportStatus {
    match existing {
        None => ImportStatus::Accepted,
        Some(e) if e.payload_sha256 == digest => ImportStatus::Duplicate,
        Some(_) => ImportStatus::Conflict,
    }
}

// Budget ledger storage and durability.

pub mod ledger;

pub use ledger::{LeaseRow, LedgerEvent, LedgerRow, LedgerTx, ReservationRow};

/// How hard a SQLite store pushes each commit to disk.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Durability {
    /// `synchronous = FULL` (the default): an `accepted` outcome survives a process crash and a
    /// power loss once the call returns.
    #[default]
    Full,
    /// `synchronous = NORMAL` in WAL mode: an `accepted` outcome survives a process crash, but the
    /// last commits before a power loss or operating-system crash may be lost. Explicit opt-in.
    Normal,
}

impl Durability {
    /// Parse `full` or `normal`.
    pub fn from_name(name: &str) -> Result<Self> {
        match name {
            "full" => Ok(Durability::Full),
            "normal" => Ok(Durability::Normal),
            other => Err(Error::at(
                Code::InvalidRequest,
                "$.durability",
                format!("durability {other:?} is not full or normal"),
            )),
        }
    }
    /// The SQLite `synchronous` setting.
    pub fn synchronous(self) -> &'static str {
        match self {
            Durability::Full => "FULL",
            Durability::Normal => "NORMAL",
        }
    }
}

/// One step of a batch import: import a prepared event, or log a rejected delivery.
#[derive(Debug, Clone)]
pub enum BatchOp {
    /// Import the canonical payload under `key`.
    Import {
        /// Redelivery key.
        key: EventKey,
        /// Canonical digest.
        payload_sha256: String,
        /// Canonical payload.
        payload: String,
    },
    /// Log a rejection (the delivery was invalid, out of scope or did not join).
    Reject(Rejection),
}

/// What one batch step did.
#[derive(Debug, Clone)]
#[allow(clippy::large_enum_variant)] // short-lived, one per batch step; boxing adds an allocation each
pub enum BatchDone {
    /// The import outcome.
    Imported(Imported),
    /// The stored rejection.
    Rejected(Rejection),
}

/// One stored capability-binding run: the digest of the request that produced it and the
/// canonical result text.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RunRow {
    /// SHA-256 of the canonical request.
    pub request_sha256: String,
    /// Canonical JSON text of the result document.
    pub result: String,
}

/// The error for a store without binding-run persistence.
pub fn runs_unsupported() -> Error {
    Error::at(
        Code::StoreFailure,
        "$",
        "this store does not keep capability-binding run results",
    )
}

/// The error a store without a budget ledger returns.
pub fn ledger_unsupported() -> Error {
    Error::at(
        Code::StoreFailure,
        "$",
        "this store does not implement the budget ledger",
    )
}
