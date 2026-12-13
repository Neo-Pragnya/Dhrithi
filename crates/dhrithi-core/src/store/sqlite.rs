//! Persistent evidence store in one embedded SQLite file.
//!
//! On-disk layout (store format 1; formats 2 to 4 add the budget ledger, binding-run and
//! scope-mode tables, see below):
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
//!
//! Format 2 (`DHR-BUDGET`) adds `budget_ledgers` (used count and ceiling per run and rule),
//! `budget_leases` (highest fencing epoch per lease), `budget_reservations` (one row per action
//! key, with its decision and settlement state; `UNIQUE(tenant, deployment_scope, run_id,
//! action_key)`) and `budget_events` (an audit row for every ledger operation, refused ones
//! included). Format 3 (`DHR-BIND`) adds `binding_runs` (one stored capability-binding result per
//! run ID, with the digest of the request that produced it; primary key `(tenant,
//! deployment_scope, run_id)`). Format 4 adds `dhrithi_scope_modes` (whether each tenant is used
//! pinned or unpinned, recorded at its first write; the other mode is refused with
//! `store_scope_mode_mismatch`).
//!
//! Formats 2 to 4 are applied together inside the first write transaction of any kind, never at
//! open or on a read, so a file that was only opened keeps format 1.

use super::{
    classify, mode_mismatch, mode_mixed, BatchDone, BatchOp, ConflictRecord, Durability, EventKey,
    EvidenceStore, ImportStatus, Imported, LeaseRow, LedgerEvent, LedgerRow, LedgerTx, Rejection,
    ReservationRow, RunRow, Scope, ScopeMode, StoredEvent,
};
use crate::error::{Code, Error, Result};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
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
    // 2: root-run budget ledger (DHR-BUDGET), applied on the first ledger operation
    "CREATE TABLE budget_ledgers (
        tenant           TEXT    NOT NULL,
        deployment_scope TEXT    NOT NULL,
        run_id           TEXT    NOT NULL,
        rule_id          TEXT    NOT NULL,
        unit             TEXT    NOT NULL,
        limit_inclusive  INTEGER NOT NULL,
        used             INTEGER NOT NULL,
        PRIMARY KEY (tenant, deployment_scope, run_id, rule_id)
     );
     CREATE TABLE budget_leases (
        tenant           TEXT    NOT NULL,
        deployment_scope TEXT    NOT NULL,
        run_id           TEXT    NOT NULL,
        lease_id         TEXT    NOT NULL,
        epoch            INTEGER NOT NULL,
        PRIMARY KEY (tenant, deployment_scope, run_id, lease_id)
     );
     CREATE TABLE budget_reservations (
        reservation_seq  INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant           TEXT    NOT NULL,
        deployment_scope TEXT    NOT NULL,
        run_id           TEXT    NOT NULL,
        rule_id          TEXT    NOT NULL,
        action_key       TEXT    NOT NULL,
        request_sha256   TEXT    NOT NULL,
        decision_id      TEXT    NOT NULL,
        admitted         INTEGER NOT NULL,
        current          INTEGER NOT NULL,
        increment        INTEGER NOT NULL,
        limit_inclusive  INTEGER NOT NULL,
        state            TEXT    NOT NULL,
        terminal         TEXT,
        lease_id         TEXT    NOT NULL,
        epoch            INTEGER NOT NULL,
        worker_id        TEXT    NOT NULL,
        request          TEXT    NOT NULL,
        decision         TEXT    NOT NULL,
        UNIQUE (tenant, deployment_scope, run_id, action_key)
     );
     CREATE TABLE budget_events (
        seq              INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant           TEXT    NOT NULL,
        deployment_scope TEXT    NOT NULL,
        run_id           TEXT    NOT NULL,
        action_key       TEXT,
        op               TEXT    NOT NULL,
        status           TEXT    NOT NULL,
        lease_id         TEXT    NOT NULL,
        epoch            INTEGER NOT NULL,
        request_sha256   TEXT,
        detail           TEXT    NOT NULL
     );",
    // 3: capability-binding run results (DHR-BIND), applied with the budget tables on the first
    // operation that needs either
    "CREATE TABLE binding_runs (
        tenant           TEXT    NOT NULL,
        deployment_scope TEXT    NOT NULL,
        run_id           TEXT    NOT NULL,
        request_sha256   TEXT    NOT NULL,
        result           TEXT    NOT NULL,
        PRIMARY KEY (tenant, deployment_scope, run_id)
     );",
    // 4: the scope mode of each tenant (pinned or unpinned), recorded at its first write; applied
    // with the other pending migrations by the first write of any kind
    "CREATE TABLE dhrithi_scope_modes (
        tenant TEXT PRIMARY KEY,
        mode   TEXT NOT NULL CHECK (mode IN ('pinned', 'unpinned'))
     );",
];

/// The format a newly opened store is created at. Later migrations (the budget ledger, the
/// binding-run table and the scope-mode table) are applied by the first write.
const BASE_FORMAT: i64 = 1;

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
    /// Set once the file is seen to record this handle's mode for the tenant. A recorded mode
    /// never changes, so later calls skip the check.
    confirmed: AtomicBool,
}

impl SqliteStore {
    /// Open (creating and migrating if needed) the store file at `path` for `scope`.
    pub fn open(path: &Path, scope: Scope) -> Result<Self> {
        Self::open_with(path, scope, Durability::Full)
    }

    /// Open with an explicit [`Durability`] (`Full` is what [`SqliteStore::open`] uses).
    pub fn open_with(path: &Path, scope: Scope, durability: Durability) -> Result<Self> {
        let conn = Connection::open(path).map_err(fail)?;
        Self::init(conn, scope, durability)
    }

    fn init(mut conn: Connection, scope: Scope, durability: Durability) -> Result<Self> {
        conn.busy_timeout(Duration::from_secs(60)).map_err(fail)?;
        conn.set_prepared_statement_cache_capacity(32);
        // WAL lets readers proceed while one writer holds the lock; FULL syncs each commit.
        // Switching a new file to WAL can report SQLITE_BUSY without consulting the busy handler
        // while another connection is creating the same file, so that step is retried here.
        retry_busy(|| conn.pragma_update(None, "journal_mode", "WAL"))?;
        conn.pragma_update(None, "synchronous", durability.synchronous())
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
        migrate_to(&tx, version, BASE_FORMAT)?;
        // a handle in the other mode than the tenant's recorded (or found) one is refused at open
        let confirmed = check_mode(&tx, &scope)?;
        tx.commit().map_err(fail)?;
        Ok(SqliteStore {
            scope,
            conn: Mutex::new(conn),
            confirmed: AtomicBool::new(confirmed),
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

    /// Refuse a read through a handle in the other mode than the tenant's.
    fn read_check(&self, conn: &Connection) -> Result<()> {
        if self.confirmed.load(Ordering::Acquire) {
            return Ok(());
        }
        if check_mode(conn, &self.scope)? {
            self.confirmed.store(true, Ordering::Release);
        }
        Ok(())
    }

    /// Inside a write transaction: bring the file to this build's format and record (or confirm)
    /// the handle's mode for the tenant; refuse the other mode or a tenant whose data already
    /// holds both. Call `confirm` after the commit.
    fn write_check(&self, tx: &Connection) -> Result<()> {
        if self.confirmed.load(Ordering::Acquire) {
            return Ok(());
        }
        upgrade(tx)?;
        claim_mode(tx, &self.scope)
    }

    fn confirm(&self) {
        self.confirmed.store(true, Ordering::Release);
    }
}

/// The first format with the `dhrithi_scope_modes` table.
const MODES_FORMAT: i64 = 4;

/// Tables holding tenant data, with the format that adds each.
const TENANT_TABLES: &[(&str, i64)] = &[
    ("decision_events", 1),
    ("decision_conflicts", 1),
    ("import_rejections", 1),
    ("budget_ledgers", 2),
    ("budget_leases", 2),
    ("budget_reservations", 2),
    ("budget_events", 2),
    ("binding_runs", 3),
];

/// The mode recorded for `tenant`, if the file has the table and a row.
fn recorded_mode(conn: &Connection, version: i64, tenant: &str) -> Result<Option<ScopeMode>> {
    if version < MODES_FORMAT {
        return Ok(None);
    }
    let found: Option<String> = conn
        .prepare_cached("SELECT mode FROM dhrithi_scope_modes WHERE tenant = ?1")
        .map_err(fail)?
        .query_row(params![tenant], |r| r.get(0))
        .optional()
        .map_err(fail)?;
    match found {
        None => Ok(None),
        Some(s) => ScopeMode::from_name(&s).map(Some).ok_or_else(|| {
            Error::at(
                Code::StoreFailure,
                "$",
                format!("unknown scope mode {s:?} recorded for tenant {tenant:?}"),
            )
        }),
    }
}

/// The modes present in the tenant's data: (pinned rows exist, unpinned rows exist).
fn data_modes(conn: &Connection, version: i64, tenant: &str) -> Result<(bool, bool)> {
    let (mut pinned, mut unpinned) = (false, false);
    for &(table, since) in TENANT_TABLES {
        if since > version {
            continue;
        }
        let (p, u): (bool, bool) = conn
            .prepare_cached(&format!(
                "SELECT EXISTS (SELECT 1 FROM {table} WHERE tenant = ?1 AND deployment_scope <> '*'),
                        EXISTS (SELECT 1 FROM {table} WHERE tenant = ?1 AND deployment_scope = '*')"
            ))
            .map_err(fail)?
            .query_row(params![tenant], |r| Ok((r.get(0)?, r.get(1)?)))
            .map_err(fail)?;
        pinned |= p;
        unpinned |= u;
    }
    Ok((pinned, unpinned))
}

/// The read rule: refuse a handle whose mode differs from the tenant's recorded mode, or (no mode
/// recorded yet, as in a file written before modes were recorded) from the only mode its data
/// holds. A tenant with data in both modes and no record stays readable through either, so it
/// can be exported. Returns true when the recorded mode is the handle's.
fn check_mode(conn: &Connection, scope: &Scope) -> Result<bool> {
    let version = current_version(conn)?;
    let mine = scope.mode();
    if let Some(m) = recorded_mode(conn, version, &scope.tenant)? {
        return if m == mine {
            Ok(true)
        } else {
            Err(mode_mismatch(&scope.tenant, m, mine))
        };
    }
    match data_modes(conn, version, &scope.tenant)? {
        (true, false) if mine == ScopeMode::Unpinned => {
            Err(mode_mismatch(&scope.tenant, ScopeMode::Pinned, mine))
        }
        (false, true) if mine == ScopeMode::Pinned => {
            Err(mode_mismatch(&scope.tenant, ScopeMode::Unpinned, mine))
        }
        _ => Ok(false),
    }
}

/// The write rule (inside an immediate transaction, on a file at this build's format): record
/// the handle's mode at the tenant's first write; refuse the other mode, and refuse any write for
/// a tenant whose existing data holds both modes.
fn claim_mode(tx: &Connection, scope: &Scope) -> Result<()> {
    let mine = scope.mode();
    if let Some(m) = recorded_mode(tx, FORMAT_VERSION, &scope.tenant)? {
        return if m == mine {
            Ok(())
        } else {
            Err(mode_mismatch(&scope.tenant, m, mine))
        };
    }
    match data_modes(tx, FORMAT_VERSION, &scope.tenant)? {
        (true, true) => return Err(mode_mixed(&scope.tenant)),
        (true, false) if mine == ScopeMode::Unpinned => {
            return Err(mode_mismatch(&scope.tenant, ScopeMode::Pinned, mine))
        }
        (false, true) if mine == ScopeMode::Pinned => {
            return Err(mode_mismatch(&scope.tenant, ScopeMode::Unpinned, mine))
        }
        _ => {}
    }
    tx.execute(
        "INSERT INTO dhrithi_scope_modes (tenant, mode) VALUES (?1, ?2)",
        params![scope.tenant, mine.as_str()],
    )
    .map_err(fail)?;
    Ok(())
}

/// Run `f` again while SQLite reports the database busy, for up to the busy timeout.
fn retry_busy<T>(mut f: impl FnMut() -> rusqlite::Result<T>) -> Result<T> {
    let deadline = std::time::Instant::now() + Duration::from_secs(60);
    loop {
        match f() {
            Err(rusqlite::Error::SqliteFailure(e, _))
                if e.code == rusqlite::ErrorCode::DatabaseBusy
                    && std::time::Instant::now() < deadline =>
            {
                std::thread::sleep(Duration::from_millis(2));
            }
            other => return other.map_err(fail),
        }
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
    let mut stmt = conn
        .prepare_cached(
            "SELECT sequence, tenant, deployment_scope, schema_major, producer, event_id, payload_sha256, payload
             FROM decision_events WHERE tenant = ?1 AND deployment_scope = ?2
             AND schema_major = ?3 AND producer = ?4 AND event_id = ?5",
        )
        .map_err(fail)?;
    stmt.query_row(
        params![tenant, dep, key.schema_major, key.producer, key.event_id],
        read_event,
    )
    .optional()
    .map_err(fail)
}

/// Apply migrations so the file reaches format `target` (inside the caller's write transaction).
fn migrate_to(conn: &Connection, version: i64, target: i64) -> Result<()> {
    if version >= target {
        return Ok(());
    }
    let from = usize::try_from(version).unwrap_or(0);
    let to = usize::try_from(target).unwrap_or(0);
    for step in &MIGRATIONS[from..to] {
        conn.execute_batch(step).map_err(fail)?;
    }
    conn.execute(
        "UPDATE dhrithi_meta SET value = ?1 WHERE key = 'format_version'",
        params![target.to_string()],
    )
    .map_err(fail)?;
    Ok(())
}

/// Rows changed on this connection since it opened (SQLite's `total_changes()`).
fn total_changes(conn: &Connection) -> Result<i64> {
    conn.query_row("SELECT total_changes()", [], |r| r.get(0))
        .map_err(fail)
}

fn current_version(conn: &Connection) -> Result<i64> {
    conn.query_row(
        "SELECT CAST(value AS INTEGER) FROM dhrithi_meta WHERE key = 'format_version'",
        [],
        |r| r.get(0),
    )
    .map_err(fail)
}

/// Classify and write one delivery inside the caller's transaction.
/// Events stored or found earlier in the same batch transaction, by key: a redelivery inside one
/// batch needs no lookup. (Lookup-then-insert is kept rather than insert-or-ignore, which would
/// consume AUTOINCREMENT sequence numbers on a refused redelivery and change the sequences.)
type BatchSeen = std::collections::HashMap<(i64, String, String), StoredEvent>;

fn import_in(
    tx: &Connection,
    tenant: &str,
    dep: &str,
    key: &EventKey,
    payload_sha256: &str,
    payload: &str,
    mut seen: Option<&mut BatchSeen>,
) -> Result<Imported> {
    let cache_key = || (key.schema_major, key.producer.clone(), key.event_id.clone());
    let cached = seen.as_deref().and_then(|m| m.get(&cache_key()).cloned());
    let existing = match cached {
        Some(e) => Some(e),
        None => {
            let found = find(tx, tenant, dep, key)?;
            if let (Some(m), Some(e)) = (seen.as_deref_mut(), found.as_ref()) {
                m.insert(cache_key(), e.clone());
            }
            found
        }
    };
    let status = classify(existing.as_ref(), payload_sha256);
    Ok(match (status, existing) {
        (ImportStatus::Accepted, _) => {
            tx.prepare_cached(
                "INSERT INTO decision_events
                 (tenant, deployment_scope, schema_major, producer, event_id, payload_sha256, payload)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            )
            .and_then(|mut st| {
                st.execute(params![
                    tenant,
                    dep,
                    key.schema_major,
                    key.producer,
                    key.event_id,
                    payload_sha256,
                    payload
                ])
            })
            .map_err(fail)?;
            let event = StoredEvent {
                sequence: tx.last_insert_rowid(),
                tenant: tenant.to_owned(),
                deployment_scope: dep.to_owned(),
                key: key.clone(),
                payload_sha256: payload_sha256.to_owned(),
                payload: payload.to_owned(),
            };
            if let Some(m) = seen {
                m.insert(cache_key(), event.clone());
            }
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
            tx.prepare_cached(
                "INSERT INTO decision_conflicts
                 (original_sequence, tenant, deployment_scope, schema_major, producer, event_id,
                  original_sha256, conflicting_sha256, conflicting_payload)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
            )
            .and_then(|mut st| {
                st.execute(params![
                    event.sequence,
                    tenant,
                    dep,
                    key.schema_major,
                    key.producer,
                    key.event_id,
                    event.payload_sha256,
                    payload_sha256,
                    payload
                ])
            })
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
    })
}

fn reject_in(conn: &Connection, mut rejection: Rejection) -> Result<Rejection> {
    conn.prepare_cached(
        "INSERT INTO import_rejections
         (tenant, deployment_scope, code, producer, event_id, raw_sha256, message)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
    )
    .and_then(|mut st| {
        st.execute(params![
            rejection.tenant,
            rejection.deployment_scope,
            rejection.code,
            rejection.producer,
            rejection.event_id,
            rejection.raw_sha256,
            rejection.message
        ])
    })
    .map_err(fail)?;
    rejection.rejection_id = conn.last_insert_rowid();
    Ok(rejection)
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
        self.write_check(&tx)?;
        let out = import_in(&tx, tenant, dep, key, payload_sha256, payload, None)?;
        tx.commit().map_err(fail)?;
        self.confirm();
        Ok(out)
    }

    fn reject(&self, rejection: Rejection) -> Result<Rejection> {
        let mut conn = self.lock()?;
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        self.write_check(&tx)?;
        let out = reject_in(&tx, rejection)?;
        tx.commit().map_err(fail)?;
        self.confirm();
        Ok(out)
    }

    fn get(&self, key: &EventKey) -> Result<Option<StoredEvent>> {
        let conn = self.lock()?;
        self.read_check(&conn)?;
        let (tenant, dep) = self.ns();
        find(&conn, tenant, dep, key)
    }

    fn events(&self) -> Result<Vec<StoredEvent>> {
        let conn = self.lock()?;
        self.read_check(&conn)?;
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
        self.read_check(&conn)?;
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
        self.read_check(&conn)?;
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

    fn apply_batch(&self, ops: Vec<BatchOp>) -> Result<Vec<BatchDone>> {
        let mut conn = self.lock()?;
        let (tenant, dep) = self.ns();
        // One immediate transaction for the whole batch: one fsync at commit, and nothing of the
        // batch is visible or durable unless all of it is.
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        if !ops.is_empty() {
            self.write_check(&tx)?;
        }
        let mut out = Vec::with_capacity(ops.len());
        let mut seen = BatchSeen::new();
        for op in ops {
            out.push(match op {
                BatchOp::Import {
                    key,
                    payload_sha256,
                    payload,
                } => BatchDone::Imported(import_in(
                    &tx,
                    tenant,
                    dep,
                    &key,
                    &payload_sha256,
                    &payload,
                    Some(&mut seen),
                )?),
                BatchOp::Reject(r) => BatchDone::Rejected(reject_in(&tx, r)?),
            });
        }
        tx.commit().map_err(fail)?;
        if !out.is_empty() {
            self.confirm();
        }
        Ok(out)
    }

    fn with_ledger(&self, f: &mut dyn FnMut(&mut dyn LedgerTx) -> Result<()>) -> Result<()> {
        let mut conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        upgrade(&tx)?;
        // a read (budget state) through a mismatched handle is refused like a write
        check_mode(&tx, &self.scope)?;
        let before = total_changes(&tx)?;
        {
            let mut ltx = SqliteTx {
                tx: &tx,
                tenant,
                dep,
            };
            f(&mut ltx)?;
        }
        // the transaction wrote tenant data: record (or confirm) the mode in the same commit
        let wrote = total_changes(&tx)? != before;
        if wrote {
            self.write_check(&tx)?;
        }
        // Dropping `tx` without commit (on any error above) rolls everything back.
        tx.commit().map_err(fail)?;
        if wrote {
            self.confirm();
        }
        Ok(())
    }

    fn run_get(&self, run_id: &str) -> Result<Option<RunRow>> {
        let conn = self.lock()?;
        self.read_check(&conn)?;
        let (tenant, dep) = self.ns();
        if current_version(&conn)? < RUNS_FORMAT {
            return Ok(None);
        }
        find_run(&conn, tenant, dep, run_id)
    }

    fn run_execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<String>,
    ) -> Result<(RunRow, bool)> {
        let mut conn = self.lock()?;
        let (tenant, dep) = self.ns();
        let tx = conn
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(fail)?;
        upgrade(&tx)?;
        check_mode(&tx, &self.scope)?;
        if let Some(row) = find_run(&tx, tenant, dep, run_id)? {
            return Ok((row, false));
        }
        self.write_check(&tx)?;
        let row = RunRow {
            request_sha256: request_sha256.to_owned(),
            result: compute()?,
        };
        tx.execute(
            "INSERT INTO binding_runs (tenant, deployment_scope, run_id, request_sha256, result)
             VALUES (?1, ?2, ?3, ?4, ?5)",
            params![tenant, dep, run_id, row.request_sha256, row.result],
        )
        .map_err(fail)?;
        tx.commit().map_err(fail)?;
        self.confirm();
        Ok((row, true))
    }
}

/// The first format that has the `binding_runs` table.
const RUNS_FORMAT: i64 = 3;

/// Bring the file to this build's format inside the caller's immediate transaction, refusing a
/// newer one. Used by every write and by every operation that needs a table beyond format 1.
fn upgrade(tx: &Connection) -> Result<()> {
    let version = current_version(tx)?;
    if version > FORMAT_VERSION {
        return Err(Error::at(
            Code::StoreFormatUnsupported,
            "$",
            format!("store format {version} is newer than this build's {FORMAT_VERSION}"),
        ));
    }
    migrate_to(tx, version, FORMAT_VERSION)
}

fn find_run(conn: &Connection, tenant: &str, dep: &str, run_id: &str) -> Result<Option<RunRow>> {
    conn.prepare_cached(
        "SELECT request_sha256, result FROM binding_runs
         WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3",
    )
    .map_err(fail)?
    .query_row(params![tenant, dep, run_id], |r| {
        Ok(RunRow {
            request_sha256: r.get(0)?,
            result: r.get(1)?,
        })
    })
    .optional()
    .map_err(fail)
}

/// The ledger transaction over one immediate SQLite transaction.
struct SqliteTx<'a> {
    tx: &'a Connection,
    tenant: &'a str,
    dep: &'a str,
}

fn u(v: i64) -> u64 {
    u64::try_from(v).unwrap_or(0)
}
fn s64(v: u64) -> i64 {
    i64::try_from(v).unwrap_or(i64::MAX)
}

const RESERVATION_COLUMNS: &str = "reservation_seq, run_id, rule_id, action_key, request_sha256,
    decision_id, admitted, current, increment, limit_inclusive, state, terminal, lease_id, epoch,
    worker_id, request, decision";

fn read_reservation(r: &rusqlite::Row<'_>) -> rusqlite::Result<ReservationRow> {
    Ok(ReservationRow {
        seq: r.get(0)?,
        run_id: r.get(1)?,
        rule_id: r.get(2)?,
        action_key: r.get(3)?,
        request_sha256: r.get(4)?,
        decision_id: r.get(5)?,
        admitted: r.get::<_, i64>(6)? != 0,
        current: u(r.get(7)?),
        increment: u(r.get(8)?),
        limit_inclusive: u(r.get(9)?),
        state: r.get(10)?,
        terminal: r.get(11)?,
        lease_id: r.get(12)?,
        epoch: u(r.get(13)?),
        worker_id: r.get(14)?,
        request: r.get(15)?,
        decision: r.get(16)?,
    })
}

fn read_ledger(r: &rusqlite::Row<'_>) -> rusqlite::Result<LedgerRow> {
    Ok(LedgerRow {
        run_id: r.get(0)?,
        rule_id: r.get(1)?,
        unit: r.get(2)?,
        limit_inclusive: u(r.get(3)?),
        used: u(r.get(4)?),
    })
}

impl LedgerTx for SqliteTx<'_> {
    fn ledger(&mut self, run_id: &str, rule_id: &str) -> Result<Option<LedgerRow>> {
        self.tx
            .prepare_cached(
                "SELECT run_id, rule_id, unit, limit_inclusive, used FROM budget_ledgers
                 WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3 AND rule_id = ?4",
            )
            .and_then(|mut st| {
                st.query_row(params![self.tenant, self.dep, run_id, rule_id], read_ledger)
                    .optional()
            })
            .map_err(fail)
    }

    fn put_ledger(&mut self, row: &LedgerRow) -> Result<()> {
        self.tx
            .prepare_cached(
                "INSERT INTO budget_ledgers
                 (tenant, deployment_scope, run_id, rule_id, unit, limit_inclusive, used)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
                 ON CONFLICT (tenant, deployment_scope, run_id, rule_id)
                 DO UPDATE SET unit = excluded.unit, limit_inclusive = excluded.limit_inclusive,
                               used = excluded.used",
            )
            .and_then(|mut st| {
                st.execute(params![
                    self.tenant,
                    self.dep,
                    row.run_id,
                    row.rule_id,
                    row.unit,
                    s64(row.limit_inclusive),
                    s64(row.used)
                ])
            })
            .map(|_| ())
            .map_err(fail)
    }

    fn lease_epoch(&mut self, run_id: &str, lease_id: &str) -> Result<Option<u64>> {
        self.tx
            .prepare_cached(
                "SELECT epoch FROM budget_leases
                 WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3 AND lease_id = ?4",
            )
            .and_then(|mut st| {
                st.query_row(params![self.tenant, self.dep, run_id, lease_id], |r| {
                    r.get::<_, i64>(0)
                })
                .optional()
            })
            .map(|v| v.map(u))
            .map_err(fail)
    }

    fn put_lease(&mut self, row: &LeaseRow) -> Result<()> {
        self.tx
            .prepare_cached(
                "INSERT INTO budget_leases (tenant, deployment_scope, run_id, lease_id, epoch)
                 VALUES (?1, ?2, ?3, ?4, ?5)
                 ON CONFLICT (tenant, deployment_scope, run_id, lease_id)
                 DO UPDATE SET epoch = excluded.epoch",
            )
            .and_then(|mut st| {
                st.execute(params![
                    self.tenant,
                    self.dep,
                    row.run_id,
                    row.lease_id,
                    s64(row.epoch)
                ])
            })
            .map(|_| ())
            .map_err(fail)
    }

    fn reservation(&mut self, run_id: &str, action_key: &str) -> Result<Option<ReservationRow>> {
        self.tx
            .prepare_cached(&format!(
                "SELECT {RESERVATION_COLUMNS} FROM budget_reservations
                 WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3 AND action_key = ?4"
            ))
            .and_then(|mut st| {
                st.query_row(
                    params![self.tenant, self.dep, run_id, action_key],
                    read_reservation,
                )
                .optional()
            })
            .map_err(fail)
    }

    fn insert_reservation(&mut self, row: &ReservationRow) -> Result<i64> {
        self.tx
            .prepare_cached(
                "INSERT INTO budget_reservations
                 (tenant, deployment_scope, run_id, rule_id, action_key, request_sha256, decision_id,
                  admitted, current, increment, limit_inclusive, state, terminal, lease_id, epoch,
                  worker_id, request, decision)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18)",
            )
            .and_then(|mut st| {
                st.execute(params![
                    self.tenant,
                    self.dep,
                    row.run_id,
                    row.rule_id,
                    row.action_key,
                    row.request_sha256,
                    row.decision_id,
                    i64::from(row.admitted),
                    s64(row.current),
                    s64(row.increment),
                    s64(row.limit_inclusive),
                    row.state,
                    row.terminal,
                    row.lease_id,
                    s64(row.epoch),
                    row.worker_id,
                    row.request,
                    row.decision
                ])
            })
            .map_err(fail)?;
        Ok(self.tx.last_insert_rowid())
    }

    fn update_reservation(&mut self, row: &ReservationRow) -> Result<()> {
        self.tx
            .prepare_cached(
                "UPDATE budget_reservations SET state = ?1, terminal = ?2, epoch = ?3
                 WHERE tenant = ?4 AND deployment_scope = ?5 AND run_id = ?6 AND action_key = ?7",
            )
            .and_then(|mut st| {
                st.execute(params![
                    row.state,
                    row.terminal,
                    s64(row.epoch),
                    self.tenant,
                    self.dep,
                    row.run_id,
                    row.action_key
                ])
            })
            .map(|_| ())
            .map_err(fail)
    }

    fn log(&mut self, e: &LedgerEvent) -> Result<i64> {
        self.tx
            .prepare_cached(
                "INSERT INTO budget_events
                 (tenant, deployment_scope, run_id, action_key, op, status, lease_id, epoch,
                  request_sha256, detail)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)",
            )
            .and_then(|mut st| {
                st.execute(params![
                    self.tenant,
                    self.dep,
                    e.run_id,
                    e.action_key,
                    e.op,
                    e.status,
                    e.lease_id,
                    s64(e.epoch),
                    e.request_sha256,
                    e.detail
                ])
            })
            .map_err(fail)?;
        Ok(self.tx.last_insert_rowid())
    }

    fn import(&mut self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported> {
        import_in(
            self.tx,
            self.tenant,
            self.dep,
            key,
            payload_sha256,
            payload,
            None,
        )
    }

    fn reservations(&mut self, run_id: &str) -> Result<Vec<ReservationRow>> {
        let mut st = self
            .tx
            .prepare_cached(&format!(
                "SELECT {RESERVATION_COLUMNS} FROM budget_reservations
                 WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3 ORDER BY reservation_seq"
            ))
            .map_err(fail)?;
        let rows = st
            .query_map(params![self.tenant, self.dep, run_id], read_reservation)
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }

    fn ledgers(&mut self, run_id: &str) -> Result<Vec<LedgerRow>> {
        let mut st = self
            .tx
            .prepare_cached(
                "SELECT run_id, rule_id, unit, limit_inclusive, used FROM budget_ledgers
                 WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3 ORDER BY rule_id",
            )
            .map_err(fail)?;
        let rows = st
            .query_map(params![self.tenant, self.dep, run_id], read_ledger)
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }

    fn events(&mut self, run_id: &str) -> Result<Vec<LedgerEvent>> {
        let mut st = self
            .tx
            .prepare_cached(
                "SELECT seq, run_id, action_key, op, status, lease_id, epoch, request_sha256, detail
                 FROM budget_events WHERE tenant = ?1 AND deployment_scope = ?2 AND run_id = ?3
                 ORDER BY seq",
            )
            .map_err(fail)?;
        let rows = st
            .query_map(params![self.tenant, self.dep, run_id], |r| {
                Ok(LedgerEvent {
                    seq: r.get(0)?,
                    run_id: r.get(1)?,
                    action_key: r.get(2)?,
                    op: r.get(3)?,
                    status: r.get(4)?,
                    lease_id: r.get(5)?,
                    epoch: u(r.get(6)?),
                    request_sha256: r.get(7)?,
                    detail: r.get(8)?,
                })
            })
            .map_err(fail)?;
        rows.collect::<rusqlite::Result<Vec<_>>>().map_err(fail)
    }
}
