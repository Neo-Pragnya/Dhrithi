//! In-process evidence store. Holds the uniqueness boundary under one mutex; nothing survives
//! the process. Several handles with different scopes can share one [`MemoryStore::shared`] state.

use super::{
    classify, ConflictRecord, EventKey, EvidenceStore, ImportStatus, Imported, Rejection, Scope,
    StoredEvent,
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

impl EvidenceStore for MemoryStore {
    fn scope(&self) -> &Scope {
        &self.scope
    }

    fn import(&self, key: &EventKey, payload_sha256: &str, payload: &str) -> Result<Imported> {
        let mut st = self.lock()?;
        let ns: NsKey = (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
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
                Ok(Imported {
                    status,
                    event,
                    conflict: None,
                    delivered_sha256: payload_sha256.to_owned(),
                })
            }
            ImportStatus::Duplicate => Ok(Imported {
                status,
                event: st.events[&ns].clone(),
                conflict: None,
                delivered_sha256: payload_sha256.to_owned(),
            }),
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
                Ok(Imported {
                    status,
                    event,
                    conflict: Some(record),
                    delivered_sha256: payload_sha256.to_owned(),
                })
            }
        }
    }

    fn reject(&self, mut rejection: Rejection) -> Result<Rejection> {
        let mut st = self.lock()?;
        rejection.rejection_id = i64::try_from(st.rejections.len()).unwrap_or(i64::MAX) + 1;
        st.rejections.push(rejection.clone());
        Ok(rejection)
    }

    fn get(&self, key: &EventKey) -> Result<Option<StoredEvent>> {
        let st = self.lock()?;
        let ns = (
            self.scope.tenant.clone(),
            self.scope.deployment_scope().to_owned(),
            key.clone(),
        );
        Ok(st.events.get(&ns).cloned())
    }

    fn events(&self) -> Result<Vec<StoredEvent>> {
        let st = self.lock()?;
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
        Ok(st
            .conflicts
            .iter()
            .filter(|c| self.in_scope(&c.tenant, &c.deployment_scope))
            .cloned()
            .collect())
    }

    fn rejections(&self) -> Result<Vec<Rejection>> {
        let st = self.lock()?;
        Ok(st
            .rejections
            .iter()
            .filter(|r| self.in_scope(&r.tenant, &r.deployment_scope))
            .cloned()
            .collect())
    }
}
