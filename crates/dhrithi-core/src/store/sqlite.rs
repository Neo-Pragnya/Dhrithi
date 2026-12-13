//! Persistent evidence store in one embedded SQLite file.
//!
//! On-disk layout (store format 1):
//!
//! | table | purpose |
//! |---|---|
//! | `dhrithi_meta(key, value)` | `format = dhrithi.store`, `format_version = <n>` |
//! | `decision_events` | one row per logical event; `UNIQUE(tenant, deployment_scope, schema_major, producer, event_id)` |
//! | `decision_conflicts` | one row per conflicting redelivery, referencing the kept event |
//! | `import_rejections` | reason code and raw-text digest of each rejected delivery (no payload) |
//!
//! Every import runs in a `BEGIN IMMEDIATE` transaction (the write lock is taken before the key is
//! read), and the unique index backs it up, so concurrent writers in any number of threads or
//! processes cannot both accept the first copy. The journal is WAL with `synchronous = FULL`.
//! Migrations are an ordered list; a later packet appends to it and never edits an applied step.
//! Opening a file written by a newer format fails with `store_format_unsupported`.

use super::{
    classify, ConflictRecord, EventKey, EvidenceStore, ImportStatus, Imported, Rejection, Scope,
    StoredEvent,
};
use crate::error::{Code, Error, Result};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use std::path::Path;
use std::sync::{Mutex, MutexGuard};
use std::time::Duration;

/// The `format` value in `dhrithi_meta`.
pub const FORMAT: &str = "dhrithi.store";

/// Ordered schema migrations. Index `i` upgrades format `i` to `i + 1`.
const MIGRATIONS: &[&str] = &[
    // 1: decision events, conflicts and rejections (DHR-WIRE)
    "CREATE TABLE decision_events (
        sequence        INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant          TEXT    NOT NULL,
        deployment_scope TEXT   NOT NULL,
        schema_major    INTEGER NOT NULL,
        producer        TEXT    NOT NULL,
        event_id        TEXT    NOT NULL,
        payload_sha256  TEXT    NOT NULL,
        payload         TEXT    NOT NULL,
        UNIQUE (tenant, deployment_scope, schema_major, producer, event_id)
     );
     CREATE TABLE decision_conflicts (
        conflict_id        INTEGER PRIMARY KEY AUTOINCREMENT,
        original_sequence  INTEGER NOT NULL REFERENCES decision_events(sequence),
        tenant             TEXT    NOT NULL,
        deployment_scope   TEXT    NOT NULL,
        schema_major       INTEGER NOT NULL,
        producer           TEXT    NOT NULL,
        event_id           TEXT    NOT NULL,
        original_sha256    TEXT    NOT NULL,
        conflicting_sha256 TEXT    NOT NULL,
        conflicting_payload TEXT   NOT NULL
     );
     CREATE TABLE import_rejections (
        rejection_id     INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant           TEXT NOT NULL,
        deployment_scope TEXT NOT NULL,
        code             TEXT NOT NULL,
        producer         TEXT,
        event_id         TEXT,
        raw_sha256       TEXT NOT NULL,
        message          TEXT NOT NULL
     );",
];

/// The store format this build writes and reads.
pub const FORMAT_VERSION: i64 = MIGRATIONS.len() as i64;

fn fail(e: rusqlite::Error) -> Error {
    Error::at(Code::StoreFailure, "$", format!("sqlite: {e}"))
}

/// A persistent store handle (one connection).
#[derive(Debug)]
pub struct SqliteStore {
    scope: Scope,
    conn: Mutex<Connection>,
}

impl SqliteStore {
    /// Open (creating and migrating if needed) the store file at `path` for `scope`.
    pub fn open(path: &Path, scope: Scope) -> Result<Self> {
        let conn = Connection::open(path).map_err(fail)?;
        Self::init(conn, scope)
    }

    fn init(mut conn: Connection, scope: Scope) -> Result<Self> {
        conn.busy_timeout(Duration::from_secs(60)).map_err(fail)?;
        // WAL lets readers proceed while one writer holds the lock; FULL syncs each commit.
        conn.pragma_update(None, "journal_mode", "WAL")
            .map_err(fail)?;
        conn.pragma_update(None, "synchronous", "FULL")
            .map_err(fail)?;
        conn.pragma_update(None, "foreign_keys", "ON")
            .map_err(fail)?;
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        tx.execute_batch(
            "CREATE TABLE IF NOT EXISTS dhrithi_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);",
        )
        .map_err(fail)?;
        let format: Option<String> = tx
            .query_row(
                "SELECT value FROM dhrithi_meta WHERE key = 'format'",
                [],
                |r| r.get(0),
            )
            .optional()
            .map_err(fail)?;
        match format.as_deref() {
            None => {
                tx.execute(
                    "INSERT INTO dhrithi_meta (key, value) VALUES ('format', ?1), ('format_version', '0')",
                    params![FORMAT],
                )
                .map_err(fail)?;
            }
            Some(FORMAT) => {}
            Some(other) => {
                return Err(Error::at(
                    Code::StoreFormatUnsupported,
                    "$",
                    format!("file holds format {other:?}, not {FORMAT:?}"),
                ))
            }
        }
        let version: i64 = tx
            .query_row(
                "SELECT CAST(value AS INTEGER) FROM dhrithi_meta WHERE key = 'format_version'",
                [],
                |r| r.get(0),
            )
            .map_err(fail)?;
        if version > FORMAT_VERSION {
            return Err(Error::at(
                Code::StoreFormatUnsupported,
                "$",
                format!("store format {version} is newer than this build's {FORMAT_VERSION}"),
            ));
        }
        for step in &MIGRATIONS[usize::try_from(version).unwrap_or(0)..] {
            tx.execute_batch(step).map_err(fail)?;
        }
        tx.execute(
            "UPDATE dhrithi_meta SET value = ?1 WHERE key = 'format_version'",
            params![FORMAT_VERSION.to_string()],
        )
        .map_err(fail)?;
        tx.commit().map_err(fail)?;
        Ok(SqliteStore {
            scope,
            conn: Mutex::new(conn),
        })
    }

    fn lock(&self) -> Result<MutexGuard<'_, Connection>> {
        self.conn
            .lock()
            .map_err(|_| Error::at(Code::StoreFailure, "$", "store connection lock poisoned"))
    }

    fn ns(&self) -> (&str, &str) {
        (&self.scope.tenant, self.scope.deployment_scope())
    }
}

fn read_event(r: &rusqlite::Row<'_>) -> rusqlite::Result<StoredEvent> {
    Ok(StoredEvent {
        sequence: r.get(0)?,
        tenant: r.get(1)?,
        deployment_scope: r.get(2)?,
        key: EventKey {
            schema_major: r.get(3)?,
            producer: r.get(4)?,
            event_id: r.get(5)?,
        },
        payload_sha256: r.get(6)?,
        payload: r.get(7)?,
    })
}

const EVENT_COLUMNS: &str =
    "sequence, tenant, deployment_scope, schema_major, producer, event_id, payload_sha256, payload";

fn find(conn: &Connection, tenant: &str, dep: &str, key: &EventKey) -> Result<Option<StoredEvent>> {
    conn.query_row(
        &format!(
            "SELECT {EVENT_COLUMNS} FROM decision_events WHERE tenant = ?1 AND deployment_scope = ?2
             AND schema_major = ?3 AND producer = ?4 AND event_id = ?5"
        ),
        params![tenant, dep, key.schema_major, key.producer, key.event_id],
        read_event,
    )
    .optional()
    .map_err(fail)
}

impl EvidenceStore for SqliteStore {
    fn scope(&self) -> &Scope {
        &self.scope
    }

    fn import(&self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported> {
        let mut conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        let existing = find(&tx, tenant, dep, key)?;
        let status = classify(existing.as_ref(), payload_sha256);
        let out = match (status, existing) {
            (ImportStatus::Accepted, _) => {
                tx.execute(
                    "INSERT INTO decision_events
                     (tenant, deployment_scope, schema_major, producer, event_id, payload_sha256, payload)
                     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
                    params![tenant, dep, key.schema_major, key.producer, key.event_id, payload_sha256, payload],
                )
                .map_err(fail)?;
                let event = StoredEvent {
                    sequence: tx.last_insert_rowid(),
                    tenant: tenant.to_owned(),
                    deployment_scope: dep.to_owned(),
                    key: key.clone(),
                    payload_sha256: payload_sha256.to_owned(),
                    payload: payload.to_owned(),
                };
                Imported {
                    status,
                    event,
                    conflict: None,
                    delivered_sha256: payload_sha256.to_owned(),
                }
            }
            (ImportStatus::Duplicate, Some(event)) => Imported {
                status,
                event,
                conflict: None,
                delivered_sha256: payload_sha256.to_owned(),
            },
            (_, Some(event)) => {
                tx.execute(
                    "INSERT INTO decision_conflicts
                     (original_sequence, tenant, deployment_scope, schema_major, producer, event_id,
                      original_sha256, conflicting_sha256, conflicting_payload)
                     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
                    params![
                        event.sequence,
                        tenant,
                        dep,
                        key.schema_major,
                        key.producer,
                        key.event_id,
                        event.payload_sha256,
                        payload_sha256,
                        payload
                    ],
                )
                .map_err(fail)?;
                let record = ConflictRecord {
                    conflict_id: tx.last_insert_rowid(),
                    original_sequence: event.sequence,
                    tenant: tenant.to_owned(),
                    deployment_scope: dep.to_owned(),
                    key: key.clone(),
                    original_sha256: event.payload_sha256.clone(),
                    conflicting_sha256: payload_sha256.to_owned(),
                    conflicting_payload: payload.to_owned(),
                };
                Imported {
                    status,
                    event,
                    conflict: Some(record),
                    delivered_sha256: payload_sha256.to_owned(),
                }
            }
            (_, None) => {
                return Err(Error::at(
                    Code::StoreFailure,
                    "$",
                    "redelivery without a stored event",
                ))
            }
        };
        tx.commit().map_err(fail)?;
        Ok(out)
    }

    fn reject(&self, mut rejection: Rejection) -> Result<Rejection> {
        let conn = self.lock()?;
        conn.execute(
            "INSERT INTO import_rejections
             (tenant, deployment_scope, code, producer, event_id, raw_sha256, message)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            params![
                rejection.tenant,
                rejection.deployment_scope,
                rejection.code,
                rejection.producer,
                rejection.event_id,
                rejection.raw_sha256,
                rejection.message
            ],
        )
        .map_err(fail)?;
        rejection.rejection_id = conn.last_insert_rowid();
        Ok(rejection)
    }

    fn get(&self, key: &EventKey) -> Result<Option<StoredEvent>> {
        let conn = self.lock()?;
        let (tenant, dep) = self.ns();
        find(&conn, tenant, dep, key)
    }

    fn events(&self) -> Result<Vec<StoredEvent>> {
        let conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let mut stmt = conn
            .prepare(&format!(
                "SELECT {EVENT_COLUMNS} FROM decision_events WHERE tenant = ?1 AND deployment_scope = ?2
                 ORDER BY sequence"
            ))
            .map_err(fail)?;
        let rows = stmt
            .query_map(params![tenant, dep], read_event)
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }

    fn conflicts(&self) -> Result<Vec<ConflictRecord>> {
        let conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let mut stmt = conn
            .prepare(
                "SELECT conflict_id, original_sequence, tenant, deployment_scope, schema_major, producer,
                        event_id, original_sha256, conflicting_sha256, conflicting_payload
                 FROM decision_conflicts WHERE tenant = ?1 AND deployment_scope = ?2 ORDER BY conflict_id",
            )
            .map_err(fail)?;
        let rows = stmt
            .query_map(params![tenant, dep], |r| {
                Ok(ConflictRecord {
                    conflict_id: r.get(0)?,
                    original_sequence: r.get(1)?,
                    tenant: r.get(2)?,
                    deployment_scope: r.get(3)?,
                    key: EventKey {
                        schema_major: r.get(4)?,
                        producer: r.get(5)?,
                        event_id: r.get(6)?,
                    },
                    original_sha256: r.get(7)?,
                    conflicting_sha256: r.get(8)?,
                    conflicting_payload: r.get(9)?,
                })
            })
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }

    fn rejections(&self) -> Result<Vec<Rejection>> {
        let conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let mut stmt = conn
            .prepare(
                "SELECT rejection_id, tenant, deployment_scope, code, producer, event_id, raw_sha256, message
                 FROM import_rejections WHERE tenant = ?1 AND deployment_scope = ?2 ORDER BY rejection_id",
            )
            .map_err(fail)?;
        let rows = stmt
            .query_map(params![tenant, dep], |r| {
                Ok(Rejection {
                    rejection_id: r.get(0)?,
                    tenant: r.get(1)?,
                    deployment_scope: r.get(2)?,
                    code: r.get(3)?,
                    producer: r.get(4)?,
                    event_id: r.get(5)?,
                    raw_sha256: r.get(6)?,
                    message: r.get(7)?,
                })
            })
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }
}
