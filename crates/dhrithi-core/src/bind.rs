//! `DHR-BIND`: pinned capability binding with every rejection reason kept.
//!
//! A binding joins five things: the pinned capability (id, digest, protocol major), the resolved
//! artifact, the Dhrithi bundle digest the runtime loaded, the runtime's supported operations, and
//! each per-run grant (its effective scopes). [`bind`] evaluates every grant separately and keeps
//! all reasons for a failed binding; an artifact advertising a protocol major the host does not
//! support leaves every binding `unresolved` and reports the supported majors.
//!
//! [`bind_run`] and [`run_result`] give run-ID idempotence over a small [`ResultLedger`] trait:
//! the first call for a run executes and stores; later reads return the stored result without a
//! second execution. [`MemoryLedger`] keeps results in process; [`StoreLedger`] keeps them in an
//! evidence store (persistent in SQLite, so a result retrieved by run ID survives a restart).

use crate::error::{Code, Error, Issue, Result};
use crate::json::{self, content_digest, obj, Limits, Value};
use crate::signals::{finish, reasons_value, require_schema, Obj, Reason};
use crate::store::EvidenceStore;
use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

/// Request schema of [`bind`].
pub const REQUEST_SCHEMA: &str = "dhrithi.bind-request/1";
/// Result schema of [`bind`].
pub const RESULT_SCHEMA: &str = "dhrithi.bind-result/1";

/// Status of one binding.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BindStatus {
    /// Every mandatory operation binds under the grant.
    Bound,
    /// At least one reason prevents the binding; all reasons are listed.
    Rejected,
    /// The artifact's protocol major is not supported: the binding cannot be interpreted.
    Unresolved,
}

impl BindStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            BindStatus::Bound => "bound",
            BindStatus::Rejected => "rejected",
            BindStatus::Unresolved => "unresolved",
        }
    }
}

struct Operation<'a> {
    id: &'a str,
    scopes: Vec<&'a str>,
    mandatory: bool,
}

/// Evaluate a binding request: one binding per grant.
pub fn bind(v: &Value) -> Result<Value> {
    require_schema(v, REQUEST_SCHEMA)?;
    bind_digested(v, &content_digest(v)?)
}

/// [`bind`] with the request's content digest already known (computed in one pass from the
/// request text by the JSON entry points, so the request is never serialized again).
pub fn bind_digested(v: &Value, request_sha256: &str) -> Result<Value> {
    require_schema(v, REQUEST_SCHEMA)?;
    let mut is: Vec<Issue> = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "host", "pins", "artifact", "runtime", "grants"],
        &mut is,
    );
    let supported: Option<Vec<u64>> = o.req("host", &mut is).and_then(|h| {
        let ho = Obj::open(h, &o.at("host"), &["supported_protocol_majors"], &mut is);
        let items = ho.nonempty("supported_protocol_majors", &mut is)?;
        let mut out = Vec::new();
        for (i, it) in items.iter().enumerate() {
            match it.as_int() {
                Some(n) if n >= 1 => out.push(n.unsigned_abs()),
                _ => is.push(Issue::new(
                    Code::InvalidValue,
                    ho.item("supported_protocol_majors", i),
                    "a protocol major is an integer of at least 1",
                )),
            }
        }
        out.sort_unstable();
        out.dedup();
        Some(out)
    });
    let pins = o.req("pins", &mut is).map(|p| {
        Obj::open(
            p,
            &o.at("pins"),
            &[
                "capability_id",
                "capability_sha256",
                "protocol_major",
                "bundle_sha256",
            ],
            &mut is,
        )
    });
    let pin = pins.as_ref().map(|p| {
        (
            p.ident("capability_id", &mut is),
            p.digest("capability_sha256", &mut is),
            p.positive("protocol_major", &mut is),
            p.digest("bundle_sha256", &mut is),
        )
    });
    let art = o.req("artifact", &mut is).map(|a| {
        Obj::open(
            a,
            &o.at("artifact"),
            &[
                "capability_id",
                "capability_sha256",
                "protocol_major",
                "operations",
            ],
            &mut is,
        )
    });
    let mut ops: Vec<Operation<'_>> = Vec::new();
    let artifact = art.as_ref().map(|a| {
        let id = a.ident("capability_id", &mut is);
        let sha = a.digest("capability_sha256", &mut is);
        let major = a.positive("protocol_major", &mut is);
        if let Some(items) = a.nonempty("operations", &mut is) {
            for (i, it) in items.iter().enumerate() {
                let oo = Obj::open(
                    it,
                    &a.item("operations", i),
                    &["operation_id", "requires_scopes", "mandatory"],
                    &mut is,
                );
                let (oid, sc, m) = (
                    oo.ident("operation_id", &mut is),
                    oo.idents("requires_scopes", &mut is),
                    oo.bool("mandatory", &mut is),
                );
                if let (Some(oid), Some(sc), Some(m)) = (oid, sc, m) {
                    if ops.iter().any(|x| x.id == oid) {
                        is.push(Issue::new(
                            Code::DuplicateRuleId,
                            oo.at("operation_id"),
                            format!("operation {oid:?} is declared twice"),
                        ));
                    }
                    ops.push(Operation {
                        id: oid,
                        scopes: sc,
                        mandatory: m,
                    });
                }
            }
        }
        (id, sha, major)
    });
    let runtime = o.req("runtime", &mut is).map(|r| {
        let ro = Obj::open(
            r,
            &o.at("runtime"),
            &["deployment_id", "loaded_bundle_sha256", "operations"],
            &mut is,
        );
        (
            ro.ident("deployment_id", &mut is),
            ro.digest("loaded_bundle_sha256", &mut is),
            ro.idents("operations", &mut is),
        )
    });
    let mut grants: Vec<(&str, Vec<&str>)> = Vec::new();
    if let Some(items) = o.nonempty("grants", &mut is) {
        for (i, it) in items.iter().enumerate() {
            let go = Obj::open(it, &o.item("grants", i), &["grant_id", "scopes"], &mut is);
            if let (Some(gid), Some(sc)) =
                (go.ident("grant_id", &mut is), go.idents("scopes", &mut is))
            {
                if grants.iter().any(|(g, _)| *g == gid) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        go.at("grant_id"),
                        format!("grant {gid:?} is listed twice"),
                    ));
                }
                grants.push((gid, sc));
            }
        }
    }
    finish("invalid binding request", is)?;
    let (
        Some(supported),
        Some((Some(pin_id), Some(pin_sha), Some(pin_major), Some(pin_bundle))),
        Some((Some(art_id), Some(art_sha), Some(art_major))),
        Some((Some(deployment), Some(loaded), Some(rt_ops))),
    ) = (supported, pin, artifact, runtime)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };

    // Artifact- and runtime-level reasons apply to every grant.
    let mut shared: Vec<Reason> = Vec::new();
    let mismatch = |code: &'static str, field: &str, expected: &str, found: &str| {
        Reason::new(code)
            .with("field", field)
            .with("expected", expected)
            .with("found", found)
    };
    if art_id != pin_id {
        shared.push(mismatch(
            "capability_id_mismatch",
            "artifact.capability_id",
            pin_id,
            art_id,
        ));
    }
    if art_sha != pin_sha {
        shared.push(mismatch(
            "capability_digest_mismatch",
            "artifact.capability_sha256",
            pin_sha,
            art_sha,
        ));
    }
    let unresolved = !supported.contains(&art_major);
    let supported_v: Value = supported.clone().into();
    if unresolved {
        shared.push(
            Reason::new("unsupported_protocol_major")
                .with("found", art_major)
                .with("supported_majors", supported_v.clone()),
        );
    }
    if art_major != pin_major {
        shared.push(
            Reason::new("protocol_major_mismatch")
                .with("field", "artifact.protocol_major")
                .with("expected", pin_major)
                .with("found", art_major),
        );
    }
    if loaded != pin_bundle {
        shared.push(mismatch(
            "bundle_digest_mismatch",
            "runtime.loaded_bundle_sha256",
            pin_bundle,
            loaded,
        ));
    }
    for op in ops.iter().filter(|op| op.mandatory) {
        if !rt_ops.contains(&op.id) {
            shared.push(Reason::new("runtime_operation_unsupported").with("operation", op.id));
        }
    }
    let requested: BTreeSet<&str> = ops
        .iter()
        .flat_map(|op| op.scopes.iter().copied())
        .collect();

    let bindings: Vec<Value> = grants
        .iter()
        .map(|(gid, scopes)| {
            let granted: BTreeSet<&str> = scopes.iter().copied().collect();
            let mut reasons = shared.clone();
            let mut bound_ops = Vec::new();
            let mut not_bound = Vec::new();
            for op in &ops {
                let missing: Vec<&str> = op
                    .scopes
                    .iter()
                    .copied()
                    .filter(|s| !granted.contains(s))
                    .collect();
                let runtime_ok = rt_ops.contains(&op.id);
                if missing.is_empty() && runtime_ok {
                    bound_ops.push(Value::from(op.id));
                    continue;
                }
                if op.mandatory {
                    for s in &missing {
                        reasons.push(
                            Reason::new("missing_scope")
                                .with("operation", op.id)
                                .with("scope", *s),
                        );
                    }
                }
                not_bound.push(obj([
                    ("operation", op.id.into()),
                    ("mandatory", op.mandatory.into()),
                    (
                        "missing_scopes",
                        Value::Array(missing.iter().map(|s| (*s).into()).collect()),
                    ),
                    ("runtime_supported", runtime_ok.into()),
                ]));
            }
            let status = if unresolved {
                BindStatus::Unresolved
            } else if reasons.is_empty() {
                BindStatus::Bound
            } else {
                BindStatus::Rejected
            };
            let effective: Vec<Value> = requested
                .iter()
                .filter(|s| granted.contains(*s))
                .map(|s| (*s).into())
                .collect();
            obj([
                ("grant_id", (*gid).into()),
                ("status", status.as_str().into()),
                ("reasons", reasons_value(&reasons)),
                (
                    "requested_scopes",
                    Value::Array(requested.iter().map(|s| (*s).into()).collect()),
                ),
                (
                    "granted_scopes",
                    Value::Array(granted.iter().map(|s| (*s).into()).collect()),
                ),
                ("effective_scopes", Value::Array(effective)),
                (
                    "bound_operations",
                    if status == BindStatus::Bound {
                        Value::Array(bound_ops)
                    } else {
                        Value::Array(Vec::new())
                    },
                ),
                ("not_bound_operations", Value::Array(not_bound)),
            ])
        })
        .collect();
    Ok(obj([
        ("schema", RESULT_SCHEMA.into()),
        (
            "pins",
            obj([
                ("capability_id", pin_id.into()),
                ("capability_sha256", pin_sha.into()),
                ("protocol_major", pin_major.into()),
                ("bundle_sha256", pin_bundle.into()),
            ]),
        ),
        ("deployment_id", deployment.into()),
        ("supported_majors", supported_v),
        ("request_sha256", request_sha256.into()),
        ("bindings", Value::Array(bindings)),
    ]))
}

// ── run-ID idempotence ───────────────────────────────────────────────────────────────────────────

/// One stored run result.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StoredRun {
    /// SHA-256 of the canonical request that produced the result.
    pub request_sha256: String,
    /// The result document.
    pub result: Arc<Value>,
}

/// Where run results live. `execute_once` must run `compute` at most once per run ID, even when
/// callers race: [`MemoryLedger`] in process, [`StoreLedger`] in an evidence store.
pub trait ResultLedger: Send + Sync {
    /// The stored result for `run_id`, without executing anything.
    fn get(&self, run_id: &str) -> Option<StoredRun>;
    /// Return the stored run, or execute `compute`, store and return it. The flag is true when this
    /// call executed.
    fn execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<Value>,
    ) -> Result<(StoredRun, bool)>;
    /// How many executions this ledger has performed.
    fn executions(&self) -> u64;
}

/// In-memory ledger (lost when the process ends).
#[derive(Debug, Default)]
pub struct MemoryLedger {
    inner: Mutex<(BTreeMap<String, StoredRun>, u64)>,
}

impl MemoryLedger {
    /// An empty ledger.
    pub fn new() -> MemoryLedger {
        MemoryLedger::default()
    }
}

impl ResultLedger for MemoryLedger {
    fn get(&self, run_id: &str) -> Option<StoredRun> {
        self.inner
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .0
            .get(run_id)
            .cloned()
    }

    fn execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<Value>,
    ) -> Result<(StoredRun, bool)> {
        let mut g = self
            .inner
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if let Some(s) = g.0.get(run_id) {
            return Ok((s.clone(), false));
        }
        let result = compute()?;
        let stored = StoredRun {
            request_sha256: request_sha256.to_owned(),
            result: Arc::new(result),
        };
        g.0.insert(run_id.to_owned(), stored.clone());
        g.1 += 1;
        Ok((stored, true))
    }

    fn executions(&self) -> u64 {
        self.inner
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .1
    }
}

/// A ledger over an evidence store: run results live in the store's scope (tenant and deployment)
/// and, for SQLite, survive a restart. `executions` counts the executions performed through this
/// ledger value.
pub struct StoreLedger<'a> {
    store: &'a dyn EvidenceStore,
    executions: &'a AtomicU64,
}

impl<'a> StoreLedger<'a> {
    /// A ledger over `store`, counting executions in `executions`.
    pub fn new(store: &'a dyn EvidenceStore, executions: &'a AtomicU64) -> StoreLedger<'a> {
        StoreLedger { store, executions }
    }
}

fn stored_run(row: crate::store::RunRow) -> Result<StoredRun> {
    Ok(StoredRun {
        result: Arc::new(json::parse_with(&row.result, Limits::BATCH)?),
        request_sha256: row.request_sha256,
    })
}

impl ResultLedger for StoreLedger<'_> {
    fn get(&self, run_id: &str) -> Option<StoredRun> {
        self.store
            .run_get(run_id)
            .ok()
            .flatten()
            .and_then(|row| stored_run(row).ok())
    }

    fn execute_once(
        &self,
        run_id: &str,
        request_sha256: &str,
        compute: &mut dyn FnMut() -> Result<Value>,
    ) -> Result<(StoredRun, bool)> {
        let (row, executed) = self
            .store
            .run_execute_once(run_id, request_sha256, &mut || {
                compute().map(|v| json::to_string(&v))
            })?;
        if executed {
            self.executions.fetch_add(1, Ordering::Relaxed);
        }
        Ok((stored_run(row)?, executed))
    }

    fn executions(&self) -> u64 {
        self.executions.load(Ordering::Relaxed)
    }
}

/// Read-only retrieval by run ID through a store, reporting a store failure as an error (the
/// [`ResultLedger::get`] form cannot).
pub fn store_run_result(store: &dyn EvidenceStore, run_id: &str) -> Result<Value> {
    check_run_id(run_id)?;
    Ok(match store.run_get(run_id)? {
        None => Value::Null,
        Some(row) => run_value(run_id, "stored", &stored_run(row)?),
    })
}

fn check_run_id(run_id: &str) -> Result<()> {
    if crate::wire::is_identifier(run_id) {
        Ok(())
    } else {
        Err(Error::at(
            Code::InvalidIdentifier,
            "$.run_id",
            "identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$",
        ))
    }
}

fn run_value(run_id: &str, outcome: &str, s: &StoredRun) -> Value {
    obj([
        ("run_id", run_id.into()),
        ("outcome", outcome.into()),
        ("request_sha256", s.request_sha256.clone().into()),
        ("result", (*s.result).clone()),
    ])
}

/// Bind under a run ID: the first call executes [`bind`] and stores the result; a repeat with the
/// same request returns it (`replayed`) without executing; a repeat with a different request
/// returns the stored result as `run_id_conflict`.
pub fn bind_run(ledger: &dyn ResultLedger, run_id: &str, request: &Value) -> Result<Value> {
    require_schema(request, REQUEST_SCHEMA)?;
    bind_run_digested(ledger, run_id, request, &content_digest(request)?)
}

/// [`bind_run`] with the request's content digest already known.
pub fn bind_run_digested(
    ledger: &dyn ResultLedger,
    run_id: &str,
    request: &Value,
    sha: &str,
) -> Result<Value> {
    check_run_id(run_id)?;
    require_schema(request, REQUEST_SCHEMA)?;
    let (stored, executed) =
        ledger.execute_once(run_id, sha, &mut || bind_digested(request, sha))?;
    let outcome = if executed {
        "executed"
    } else if stored.request_sha256 == sha {
        "replayed"
    } else {
        "run_id_conflict"
    };
    Ok(run_value(run_id, outcome, &stored))
}

/// Read-only retrieval by run ID: the stored result, or `null`. Never executes.
pub fn run_result(ledger: &dyn ResultLedger, run_id: &str) -> Result<Value> {
    check_run_id(run_id)?;
    Ok(ledger
        .get(run_id)
        .map_or(Value::Null, |s| run_value(run_id, "stored", &s)))
}
