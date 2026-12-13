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
}

/// Classify a delivery against the existing logical event, if any.
pub(crate) fn classify(existing: Option<&StoredEvent>, digest: &str) -> ImportStatus {
    match existing {
        None => ImportStatus::Accepted,
        Some(e) if e.payload_sha256 == digest => ImportStatus::Duplicate,
        Some(_) => ImportStatus::Conflict,
    }
}
