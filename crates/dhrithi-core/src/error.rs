//! Errors with stable machine-readable reason codes.
//!
//! A malformed or out-of-profile input is an [`Error`]. A valid input with a bad outcome
//! (insufficient coverage, identity mismatch, a conflicting redelivery, a failed verdict) is a
//! result status, never an error.

use std::fmt;

/// Stable reason codes. The string form ([`Code::as_str`]) is part of the public contract:
/// a code is never renamed or reused with another meaning.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Code {
    // ── strict reader (wire profile) ─────────────────────────────────────────────
    /// The text is not JSON (syntax error, trailing data, NaN, control character in a string).
    InvalidJson,
    /// An object repeats a key.
    DuplicateKey,
    /// A number has a fraction or an exponent: binary floats are outside the v1 profile.
    FloatNotAllowed,
    /// A string or key holds a character outside ASCII (raw or escaped).
    NonAsciiString,
    /// An integer is outside the safe range |n| <= 9,007,199,254,740,991.
    UnsafeInteger,
    /// The document is larger than the reader's size bound.
    InputTooLarge,
    /// Arrays and objects nest deeper than the reader's bound.
    NestingTooDeep,
    // ── closed v1 records ────────────────────────────────────────────────────────
    /// The `schema` field is missing or names a record kind or major this reader does not support.
    UnsupportedMajor,
    /// A record or nested item is not a JSON object.
    NotAnObject,
    /// A required field is absent.
    MissingField,
    /// A field is not part of the closed schema.
    UnknownField,
    /// A field has the wrong JSON type.
    InvalidType,
    /// An identifier does not match `^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$`.
    InvalidIdentifier,
    /// A digest is not 64 lowercase hexadecimal characters.
    InvalidDigest,
    /// A field holds a value outside its constant or enumeration.
    InvalidValue,
    /// An integer is outside the field's range.
    OutOfRange,
    /// A timestamp is not a calendar-valid UTC instant in whole seconds ending in `Z`.
    InvalidTime,
    /// An array that needs at least one item is empty.
    EmptyArray,
    /// Two rules (or claims, or checks) share an identifier.
    DuplicateRuleId,
    /// A decision's action contradicts its own inclusive limit.
    ActionContradictsLimit,
    // ── compiler ─────────────────────────────────────────────────────────────────
    /// An obligation names a source requirement that the requirement set does not declare.
    UnresolvedSource,
    /// A source requirement is declared twice with different revisions.
    AmbiguousSource,
    /// An obligation does not say whether its bound is inclusive or exclusive.
    AmbiguousBoundary,
    /// A comparison operator other than `<=` or `<`.
    UnsupportedComparison,
    /// A bound that no non-negative count can satisfy (for example `< 0`).
    UnsatisfiableBound,
    /// A unit the v1 contract profile cannot express.
    UnsupportedUnit,
    /// A scope the v1 contract profile cannot express.
    UnsupportedScope,
    /// An enforcement point the v1 contract profile cannot express.
    UnsupportedEnforcementPoint,
    /// A required mode the v1 contract profile cannot express.
    UnsupportedMode,
    // ── import and store ─────────────────────────────────────────────────────────
    /// An event belongs to another deployment than the one the store is pinned to.
    OutOfScope,
    /// An event does not join to the bundle it was imported against.
    BundleJoinFailed,
    /// The store file was written by a newer, unsupported store format.
    StoreFormatUnsupported,
    /// The embedded store failed (I/O, locking, corruption).
    StoreFailure,
    // ── request envelope ─────────────────────────────────────────────────────────
    /// A request argument has the wrong shape.
    InvalidRequest,
    // budget ledger and provenance
    /// A budget unit that is typed but not supported in this release (only reserved attempts).
    UnsupportedBudgetUnit,
    /// A reservation's inclusive limit differs from the limit its run's ledger was opened with.
    BudgetLimitMismatch,
    /// A manifest names two artifacts with the same name.
    DuplicateArtifact,
    /// A manifest path is absolute or leaves the manifest's directory.
    UnsafePath,
    // store scope mode
    /// The store file records the tenant as used pinned to a deployment (or unpinned), and this
    /// handle is opened in the other mode; or the file holds both modes for the tenant already.
    StoreScopeModeMismatch,
}

impl Code {
    /// The stable string form of the code.
    pub fn as_str(self) -> &'static str {
        match self {
            Code::InvalidJson => "invalid_json",
            Code::DuplicateKey => "duplicate_key",
            Code::FloatNotAllowed => "float_not_allowed",
            Code::NonAsciiString => "non_ascii_string",
            Code::UnsafeInteger => "unsafe_integer",
            Code::InputTooLarge => "input_too_large",
            Code::NestingTooDeep => "nesting_too_deep",
            Code::UnsupportedMajor => "unsupported_major",
            Code::NotAnObject => "not_an_object",
            Code::MissingField => "missing_field",
            Code::UnknownField => "unknown_field",
            Code::InvalidType => "invalid_type",
            Code::InvalidIdentifier => "invalid_identifier",
            Code::InvalidDigest => "invalid_digest",
            Code::InvalidValue => "invalid_value",
            Code::OutOfRange => "out_of_range",
            Code::InvalidTime => "invalid_time",
            Code::EmptyArray => "empty_array",
            Code::DuplicateRuleId => "duplicate_rule_id",
            Code::ActionContradictsLimit => "action_contradicts_limit",
            Code::UnresolvedSource => "unresolved_source",
            Code::AmbiguousSource => "ambiguous_source",
            Code::AmbiguousBoundary => "ambiguous_boundary",
            Code::UnsupportedComparison => "unsupported_comparison",
            Code::UnsatisfiableBound => "unsatisfiable_bound",
            Code::UnsupportedUnit => "unsupported_unit",
            Code::UnsupportedScope => "unsupported_scope",
            Code::UnsupportedEnforcementPoint => "unsupported_enforcement_point",
            Code::UnsupportedMode => "unsupported_mode",
            Code::OutOfScope => "out_of_scope",
            Code::BundleJoinFailed => "bundle_join_failed",
            Code::StoreFormatUnsupported => "store_format_unsupported",
            Code::StoreFailure => "store_failure",
            Code::InvalidRequest => "invalid_request",
            // budget ledger and provenance
            Code::UnsupportedBudgetUnit => "unsupported_budget_unit",
            Code::BudgetLimitMismatch => "budget_limit_mismatch",
            Code::DuplicateArtifact => "duplicate_artifact",
            Code::UnsafePath => "unsafe_path",
            Code::StoreScopeModeMismatch => "store_scope_mode_mismatch",
        }
    }

    /// Every code, in declaration order (used by tests and documentation generators).
    pub const ALL: [Code; 34] = [
        Code::InvalidJson,
        Code::DuplicateKey,
        Code::FloatNotAllowed,
        Code::NonAsciiString,
        Code::UnsafeInteger,
        Code::InputTooLarge,
        Code::NestingTooDeep,
        Code::UnsupportedMajor,
        Code::NotAnObject,
        Code::MissingField,
        Code::UnknownField,
        Code::InvalidType,
        Code::InvalidIdentifier,
        Code::InvalidDigest,
        Code::InvalidValue,
        Code::OutOfRange,
        Code::InvalidTime,
        Code::EmptyArray,
        Code::DuplicateRuleId,
        Code::ActionContradictsLimit,
        Code::UnresolvedSource,
        Code::AmbiguousSource,
        Code::AmbiguousBoundary,
        Code::UnsupportedComparison,
        Code::UnsatisfiableBound,
        Code::UnsupportedUnit,
        Code::UnsupportedScope,
        Code::UnsupportedEnforcementPoint,
        Code::UnsupportedMode,
        Code::OutOfScope,
        Code::BundleJoinFailed,
        Code::StoreFormatUnsupported,
        Code::StoreFailure,
        Code::InvalidRequest,
    ];

    /// The error family, which the Python layer maps to an exception class.
    pub fn family(self) -> &'static str {
        match self {
            Code::UnsupportedMajor | Code::StoreFormatUnsupported => "unsupported_version",
            Code::UnresolvedSource
            | Code::AmbiguousSource
            | Code::AmbiguousBoundary
            | Code::UnsupportedComparison
            | Code::UnsatisfiableBound
            | Code::UnsupportedUnit
            | Code::UnsupportedScope
            | Code::UnsupportedEnforcementPoint
            | Code::UnsupportedMode => "compile",
            Code::OutOfScope | Code::StoreFailure | Code::StoreScopeModeMismatch => "store",
            _ => "validation",
        }
    }
}

impl Code {
    /// The codes added after the contract boundary (budget ledger, provenance, store scope
    /// mode), in declaration order. `ALL` keeps the contract-boundary codes; together the two
    /// lists name every code.
    pub const LEDGER: [Code; 5] = [
        Code::UnsupportedBudgetUnit,
        Code::BudgetLimitMismatch,
        Code::DuplicateArtifact,
        Code::UnsafePath,
        Code::StoreScopeModeMismatch,
    ];
}

impl fmt::Display for Code {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// One problem found in an input, located by a JSON path such as `$.rules[0].unit`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Issue {
    /// Stable reason code.
    pub code: Code,
    /// Location of the problem (`$` is the document root).
    pub path: String,
    /// Human-readable explanation; free to change between releases.
    pub message: String,
}

impl Issue {
    /// Build an issue.
    pub fn new(code: Code, path: impl Into<String>, message: impl Into<String>) -> Self {
        Issue {
            code,
            path: path.into(),
            message: message.into(),
        }
    }
}

/// A rejected input: the leading reason code, a message, and every issue found.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
#[error("{code}: {message}")]
pub struct Error {
    /// The leading reason code (the code of the first issue when there are several).
    pub code: Code,
    /// Human-readable summary.
    pub message: String,
    /// Every issue found, in document order.
    pub issues: Vec<Issue>,
}

impl Error {
    /// An error with a single issue at `path`.
    pub fn at(code: Code, path: impl Into<String>, message: impl Into<String>) -> Self {
        let message = message.into();
        let issue = Issue::new(code, path, message.clone());
        Error {
            code,
            message,
            issues: vec![issue],
        }
    }

    /// An error from a non-empty list of issues; the first issue leads.
    ///
    /// # Panics
    /// Never: callers pass at least one issue; an empty list yields an `invalid_request` error.
    pub fn from_issues(summary: impl Into<String>, issues: Vec<Issue>) -> Self {
        let code = issues.first().map_or(Code::InvalidRequest, |i| i.code);
        Error {
            code,
            message: summary.into(),
            issues,
        }
    }
}

/// Result alias for the core.
pub type Result<T> = std::result::Result<T, Error>;

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn codes_are_unique_and_snake_case() {
        let names: BTreeSet<&str> = Code::ALL.iter().map(|c| c.as_str()).collect();
        assert_eq!(names.len(), Code::ALL.len());
        for name in names {
            assert!(name.chars().all(|c| c.is_ascii_lowercase() || c == '_'));
        }
    }

    // budget ledger and provenance
    #[test]
    fn ledger_codes_are_unique_across_both_lists() {
        let all: Vec<Code> = Code::ALL
            .iter()
            .chain(Code::LEDGER.iter())
            .copied()
            .collect();
        let names: BTreeSet<&str> = all.iter().map(|c| c.as_str()).collect();
        assert_eq!(names.len(), all.len());
        assert_eq!(Code::UnsupportedBudgetUnit.family(), "validation");
        assert_eq!(Code::UnsafePath.family(), "validation");
        assert_eq!(Code::StoreScopeModeMismatch.family(), "store");
    }
}
