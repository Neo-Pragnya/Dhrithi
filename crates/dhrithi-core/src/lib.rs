//! Dhrithi core: the obligations an agent runtime must honor and the evidence needed to assess them.
//!
//! Contract boundary:
//!
//! - [`json`]: the strict v1 wire profile reader, the one-pass canonicalizer and the content digest.
//! - [`wire`]: closed validators for `dhrithi.contract/1`, `dhrithi.receipt/1`, `dhrithi.decision/1`.
//! - [`compile`]: requirement set → contract bundle, and the compile-to-target capability matrix.
//! - [`coverage`]: receipt-against-bundle coverage with denominators.
//! - [`admission`]: the inclusive admission boundary.
//! - [`verdict`]: hard-gate verdict aggregation.
//! - [`store`] and [`import`]: scoped, atomic decision import (in memory or in SQLite).
//! - [`batch`]: bytes-in and many-records entry points; [`parallel`]: the one threading policy.
//!
//! Evidence and runtime semantics:
//!
//! - [`budget`]: the root-run budget ledger (atomic reserve, replay, fencing, settlement).
//! - [`provenance`]: evidence manifests, the offline verifier and semantic release diffs.
//! - [`obs`]: observation windows over counter readings; [`slo`]: SLO burn rates, alerts and
//!   experiments; [`bind`]: pinned capability binding; [`regress`]: incident regression cases.
//!   [`signals`] holds the exact ratio type and record reader they share.
//! - [`api`] and [`signals_api`]: JSON-text entry points used by the Python bridge.
//!
//! The core never reads a clock, never iterates a hash map into an output, and has no I/O except
//! the SQLite store file and the evidence files the verifier is pointed at.

#![forbid(unsafe_code)]

pub mod admission;
pub mod api;
pub mod batch;
pub mod bind;
pub mod budget;
pub mod compile;
pub mod coverage;
pub mod error;
pub mod import;
pub mod json;
pub mod obs;
pub mod parallel;
pub mod provenance;
pub mod regress;
pub mod signals;
pub mod signals_api;
pub mod slo;
pub mod store;
pub mod verdict;
pub mod wire;

/// The crate version (also the Python package version).
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
