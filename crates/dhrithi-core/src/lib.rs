//! Dhrithi core: the obligations an agent runtime must honor and the evidence needed to assess them.
//!
//! - [`json`]: the strict v1 wire profile reader, canonical serializer and content digest.
//! - [`wire`]: closed validators for `dhrithi.contract/1`, `dhrithi.receipt/1`, `dhrithi.decision/1`.
//! - [`compile`]: requirement set → contract bundle, and the compile-to-target capability matrix.
//! - [`coverage`]: receipt-against-bundle coverage with denominators.
//! - [`admission`]: the inclusive admission boundary.
//! - [`verdict`]: hard-gate verdict aggregation.
//! - [`store`] and [`import`]: scoped, atomic decision import (in memory or in SQLite).
//! - [`api`]: JSON-text entry points used by the Python bridge.
//!
//! The core never reads a clock, never iterates a hash map into an output, and has no I/O except
//! the SQLite store file.

#![forbid(unsafe_code)]

pub mod admission;
pub mod api;
pub mod compile;
pub mod coverage;
pub mod error;
pub mod import;
pub mod json;
pub mod store;
pub mod verdict;
pub mod wire;

// --- ledger (Stage B) ---
pub mod batch;
pub mod budget;
pub mod provenance;
// --- signals (Stage B) ---
pub mod bind;
pub mod obs;
pub mod regress;
pub mod signals;
pub mod signals_api;
pub mod slo;

/// The crate version (also the Python package version).
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
