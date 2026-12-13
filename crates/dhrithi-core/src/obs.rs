//! `DHR-OBS`: observation windows over captured counters and events.
//!
//! - [`project_window`]: two counter readings per signal (requests, errors) over a half-open window
//!   `[start, end)` → exact deltas, the error fraction with its measured denominator, an inclusive
//!   freshness classification against an injected `as_of` clock, and a consumer projection that
//!   keeps `unknown`, `zero_traffic`, `stale` and `incomplete` apart from `measured`.
//! - [`normalize_events`]: keeps capture time and receive time separately, never replaces a missing
//!   or invalid capture time with the receive time, and attaches each event to the deployment active
//!   at its capture time.
//! - [`project_series`]: the batch path: many consecutive samples → one window per pair, with a
//!   compact result.
//!
//! The core never reads a clock: every age is `as_of - observed_at` with `as_of` supplied by the caller.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{obj, Value};
use crate::signals::{
    epoch_seconds, finish, reasons_value, require_schema, safe_int, Obj, Ratio, Reason,
};

/// Request schema of [`project_window`].
pub const WINDOW_SCHEMA: &str = "dhrithi.obs-window/1";
/// Result schema of [`project_window`].
pub const PROJECTION_SCHEMA: &str = "dhrithi.obs-projection/1";
/// Request schema of [`normalize_events`].
pub const EVENTS_SCHEMA: &str = "dhrithi.obs-events/1";
/// Result schema of [`normalize_events`].
pub const NORMALIZATION_SCHEMA: &str = "dhrithi.obs-event-normalization/1";
/// Request schema of [`project_series`].
pub const SERIES_SCHEMA: &str = "dhrithi.obs-series/1";
/// Result schema of [`project_series`].
pub const SERIES_RESULT_SCHEMA: &str = "dhrithi.obs-series-projection/1";

/// Freshness classification of one reading.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Freshness {
    /// `0 <= as_of - observed_at <= max_age_s` (the limit is inclusive).
    Fresh,
    /// `as_of - observed_at > max_age_s`.
    Stale,
    /// The reading is absent or observed after `as_of`: its age cannot be stated.
    Unknown,
}

impl Freshness {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            Freshness::Fresh => "fresh",
            Freshness::Stale => "stale",
            Freshness::Unknown => "unknown",
        }
    }
}

/// Classify an age under an inclusive limit. `age_s` is `None` when the reading is missing.
pub fn classify(age_s: Option<i64>, max_age_s: u64) -> Freshness {
    match age_s {
        None => Freshness::Unknown,
        Some(a) if a < 0 => Freshness::Unknown,
        Some(a) if a.unsigned_abs() <= max_age_s => Freshness::Fresh,
        Some(_) => Freshness::Stale,
    }
}

/// A versioned freshness profile (the version is carried into every projection).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FreshnessProfile {
    /// Profile identifier.
    pub profile_id: String,
    /// Profile version.
    pub version: u64,
    /// Inclusive maximum age in seconds.
    pub max_age_s: u64,
}

impl FreshnessProfile {
    fn read(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<FreshnessProfile> {
        let o = Obj::open(v, path, &["profile_id", "version", "max_age_s"], is);
        let (id, ver, max) = (
            o.ident("profile_id", is),
            o.positive("version", is),
            o.uint("max_age_s", is),
        );
        Some(FreshnessProfile {
            profile_id: id?.to_owned(),
            version: ver?,
            max_age_s: max?,
        })
    }

    fn to_value(&self) -> Value {
        obj([
            ("profile_id", self.profile_id.clone().into()),
            ("version", self.version.into()),
            ("max_age_s", self.max_age_s.into()),
            ("limit", "inclusive".into()),
        ])
    }
}

/// Window status, in precedence order (the first that applies wins).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WindowStatus {
    /// A reading is missing or its age cannot be stated.
    Unknown,
    /// The interval cannot be measured (an undetailed counter reset, inconsistent counters).
    Incomplete,
    /// Every reading exists but at least one is older than the profile allows.
    Stale,
    /// The request delta is zero: the error fraction is undefined, not zero.
    ZeroTraffic,
    /// Fresh, complete readings with traffic.
    Measured,
}

impl WindowStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            WindowStatus::Unknown => "unknown",
            WindowStatus::Incomplete => "incomplete",
            WindowStatus::Stale => "stale",
            WindowStatus::ZeroTraffic => "zero_traffic",
            WindowStatus::Measured => "measured",
        }
    }
}

#[derive(Debug, Clone, Copy)]
struct Reading {
    value: u64,
    observed_at: i64,
    observed_text_idx: usize,
}

#[derive(Debug, Clone)]
struct Counter {
    start: Option<Reading>,
    end: Option<Reading>,
    value_before_reset: Option<u64>,
}

fn read_reading(
    v: &Value,
    path: &str,
    times: &mut Vec<String>,
    is: &mut Vec<Issue>,
) -> Option<Reading> {
    let o = Obj::open(v, path, &["value", "observed_at"], is);
    let value = o.uint("value", is);
    let text = o.str("observed_at", is);
    let at = o.time("observed_at", is);
    let (value, at, text) = (value?, at?, text?);
    times.push(text.to_owned());
    Some(Reading {
        value,
        observed_at: at,
        observed_text_idx: times.len() - 1,
    })
}

fn read_counter(
    v: &Value,
    path: &str,
    times: &mut Vec<String>,
    is: &mut Vec<Issue>,
) -> Option<Counter> {
    let o = Obj::open(v, path, &["start", "end", "reset"], is);
    let start = o.nullable("start", is, |v, is| {
        read_reading(v, &o.at("start"), times, is)
    });
    let end = o.nullable("end", is, |v, is| read_reading(v, &o.at("end"), times, is));
    if !o.has("start") {
        o.req("start", is);
    }
    if !o.has("end") {
        o.req("end", is);
    }
    let value_before_reset = o.nullable("reset", is, |v, is| {
        let r = Obj::open(v, &o.at("reset"), &["value_before_reset"], is);
        r.uint("value_before_reset", is)
    });
    Some(Counter {
        start,
        end,
        value_before_reset,
    })
}

/// How a counter's delta was obtained.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ResetKind {
    None,
    Detailed,
    Undetailed,
}

impl ResetKind {
    fn as_str(self) -> &'static str {
        match self {
            ResetKind::None => "none",
            ResetKind::Detailed => "detailed",
            ResetKind::Undetailed => "undetailed",
        }
    }
}

struct CounterResult {
    delta: Option<u64>,
    reset: ResetKind,
    value: Value,
    missing: bool,
    worst: Freshness,
    max_age: Option<i64>,
}

fn counter_delta(c: &Counter, name: &str, issues: &mut Vec<Reason>) -> (Option<u64>, ResetKind) {
    let (Some(s), Some(e)) = (c.start, c.end) else {
        return (None, ResetKind::None);
    };
    match c.value_before_reset {
        Some(before) if before >= s.value => {
            (Some(before - s.value + e.value), ResetKind::Detailed)
        }
        Some(before) => {
            issues.push(
                Reason::new("reset_detail_inconsistent")
                    .with("counter", name)
                    .with("value_before_reset", before)
                    .with("start_value", s.value),
            );
            (None, ResetKind::Undetailed)
        }
        None if e.value >= s.value => (Some(e.value - s.value), ResetKind::None),
        None => {
            issues.push(
                Reason::new("counter_reset_without_details")
                    .with("counter", name)
                    .with("start_value", s.value)
                    .with("end_value", e.value),
            );
            (None, ResetKind::Undetailed)
        }
    }
}

fn project_counter(
    c: &Counter,
    name: &str,
    as_of: i64,
    profile: &FreshnessProfile,
    times: &[String],
    issues: &mut Vec<Reason>,
) -> CounterResult {
    let (delta, reset) = counter_delta(c, name, issues);
    let mut worst = Freshness::Fresh;
    let mut max_age: Option<i64> = None;
    let mut missing = false;
    let mut reading_value = |r: Option<Reading>, which: &str, issues: &mut Vec<Reason>| match r {
        None => {
            missing = true;
            worst = Freshness::Unknown;
            issues.push(
                Reason::new("missing_reading")
                    .with("counter", name)
                    .with("reading", which),
            );
            Value::Null
        }
        Some(r) => {
            let age = as_of - r.observed_at;
            // Freshness is a property of the latest reading: the start reading of a window is old
            // by construction, so only its future-dated case (unknown age) affects the status.
            let is_end = which == "end";
            let f = match classify(Some(age), profile.max_age_s) {
                Freshness::Stale if !is_end => Freshness::Fresh,
                other => other,
            };
            match f {
                Freshness::Unknown => {
                    worst = Freshness::Unknown;
                    issues.push(
                        Reason::new("observed_after_as_of")
                            .with("counter", name)
                            .with("reading", which),
                    );
                }
                Freshness::Stale => {
                    if worst == Freshness::Fresh {
                        worst = Freshness::Stale;
                    }
                    issues.push(
                        Reason::new("stale_reading")
                            .with("counter", name)
                            .with("reading", which)
                            .with("age_s", age)
                            .with("max_age_s", profile.max_age_s),
                    );
                }
                Freshness::Fresh => {}
            }
            if age >= 0 && is_end {
                max_age = Some(max_age.map_or(age, |m| m.max(age)));
            }
            obj([
                ("value", r.value.into()),
                ("observed_at", times[r.observed_text_idx].clone().into()),
                ("age_s", if age >= 0 { age.into() } else { Value::Null }),
                (
                    "freshness",
                    if is_end || f == Freshness::Unknown {
                        f.as_str().into()
                    } else {
                        Value::Null
                    },
                ),
            ])
        }
    };
    let start = reading_value(c.start, "start", issues);
    let end = reading_value(c.end, "end", issues);
    CounterResult {
        delta,
        reset,
        value: obj([
            ("start", start),
            ("end", end),
            // beyond the safe integer range the delta is withheld as null, like a ratio part
            (
                "delta",
                delta.map_or(Value::Null, |d| safe_int(u128::from(d))),
            ),
            ("reset", reset.as_str().into()),
        ]),
        missing,
        worst,
        max_age,
    }
}

/// Project one observation window. See the module documentation for the request shape.
pub fn project_window(v: &Value) -> Result<Value> {
    require_schema(v, WINDOW_SCHEMA)?;
    let mut is: Vec<Issue> = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &[
            "schema",
            "window_id",
            "signal",
            "start",
            "end",
            "as_of",
            "freshness",
            "requests",
            "errors",
        ],
        &mut is,
    );
    let window_id = o.ident("window_id", &mut is);
    let signal = o.ident("signal", &mut is);
    let start_text = o.str("start", &mut is);
    let end_text = o.str("end", &mut is);
    let as_of_text = o.str("as_of", &mut is);
    let start = o.time("start", &mut is);
    let end = o.time("end", &mut is);
    let as_of = o.time("as_of", &mut is);
    let profile = o
        .req("freshness", &mut is)
        .and_then(|f| FreshnessProfile::read(f, &o.at("freshness"), &mut is));
    let mut times = Vec::new();
    let requests = o
        .req("requests", &mut is)
        .and_then(|c| read_counter(c, &o.at("requests"), &mut times, &mut is));
    let errors = o
        .req("errors", &mut is)
        .and_then(|c| read_counter(c, &o.at("errors"), &mut times, &mut is));
    if let (Some(s), Some(e)) = (start, end) {
        if e <= s {
            is.push(Issue::new(
                Code::InvalidValue,
                "$.end",
                "the window is half-open [start, end): end must be after start",
            ));
        }
    }
    finish("invalid observation window", std::mem::take(&mut is))?;
    let (
        Some(window_id),
        Some(signal),
        Some(start),
        Some(end),
        Some(as_of),
        Some(profile),
        Some(requests),
        Some(errors),
        Some(start_text),
        Some(end_text),
        Some(as_of_text),
    ) = (
        window_id, signal, start, end, as_of, profile, requests, errors, start_text, end_text,
        as_of_text,
    )
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };

    let mut issues: Vec<Reason> = Vec::new();
    let req = project_counter(&requests, "requests", as_of, &profile, &times, &mut issues);
    let err = project_counter(&errors, "errors", as_of, &profile, &times, &mut issues);
    let interval = u128::from((end - start).unsigned_abs());

    let mut inconsistent = false;
    if let (Some(r), Some(e)) = (req.delta, err.delta) {
        if e > r {
            inconsistent = true;
            issues.push(
                Reason::new("errors_exceed_requests")
                    .with("errors_delta", safe_int(u128::from(e)))
                    .with("requests_delta", safe_int(u128::from(r))),
            );
        }
    }
    let withheld = req.reset == ResetKind::Undetailed || err.reset == ResetKind::Undetailed;
    let (fraction, rate) = if withheld || inconsistent {
        (None, None)
    } else {
        match (req.delta, err.delta) {
            (Some(r), Some(e)) => (
                Ratio::new(u128::from(e), u128::from(r)),
                Ratio::new(u128::from(r), interval),
            ),
            (Some(r), None) => (None, Ratio::new(u128::from(r), interval)),
            _ => (None, None),
        }
    };
    let missing = req.missing || err.missing;
    let unknown = missing || req.worst == Freshness::Unknown || err.worst == Freshness::Unknown;
    let stale = req.worst == Freshness::Stale || err.worst == Freshness::Stale;
    let status = if unknown {
        WindowStatus::Unknown
    } else if withheld || inconsistent {
        WindowStatus::Incomplete
    } else if stale {
        WindowStatus::Stale
    } else if req.delta == Some(0) {
        WindowStatus::ZeroTraffic
    } else {
        WindowStatus::Measured
    };
    let max_age = match (req.max_age, err.max_age) {
        (Some(a), Some(b)) => Some(a.max(b)),
        (a, b) => a.or(b),
    };
    let consumer = match status {
        WindowStatus::Measured => obj([
            ("state", "measured".into()),
            ("value", Ratio::opt_value(fraction)),
            ("age_s", max_age.into()),
        ]),
        WindowStatus::Stale => obj([
            ("state", "stale".into()),
            ("value", Value::Null),
            ("last_value", Ratio::opt_value(fraction)),
            ("age_s", max_age.into()),
        ]),
        WindowStatus::ZeroTraffic => obj([
            ("state", "zero_traffic".into()),
            ("value", Value::Null),
            ("denominator", 0i64.into()),
            ("age_s", max_age.into()),
        ]),
        WindowStatus::Incomplete | WindowStatus::Unknown => obj([
            ("state", status.as_str().into()),
            ("value", Value::Null),
            (
                "reasons",
                Value::Array(issues.iter().map(|r| r.code.into()).collect()),
            ),
        ]),
    };
    Ok(obj([
        ("schema", PROJECTION_SCHEMA.into()),
        ("window_id", window_id.into()),
        ("signal", signal.into()),
        ("start", start_text.into()),
        ("end", end_text.into()),
        ("interval", "half_open".into()),
        ("interval_s", (end - start).into()),
        ("as_of", as_of_text.into()),
        ("freshness_profile", profile.to_value()),
        ("status", status.as_str().into()),
        (
            "counters",
            obj([("requests", req.value), ("errors", err.value)]),
        ),
        ("error_fraction", Ratio::opt_value(fraction)),
        ("request_rate_per_s", Ratio::opt_value(rate)),
        ("issues", reasons_value(&issues)),
        ("consumer", consumer),
    ]))
}

// ── events ───────────────────────────────────────────────────────────────────────────────────────

/// Normalize a batch of received events. See the module documentation.
pub fn normalize_events(v: &Value) -> Result<Value> {
    require_schema(v, EVENTS_SCHEMA)?;
    let mut is: Vec<Issue> = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "source", "deployments", "window", "events"],
        &mut is,
    );
    let source = o.ident("source", &mut is);
    let mut deployments: Vec<(i64, String)> = Vec::new();
    if let Some(items) = o.array("deployments", &mut is) {
        for (i, item) in items.iter().enumerate() {
            let d = Obj::open(
                item,
                &o.item("deployments", i),
                &["deployment_id", "active_from"],
                &mut is,
            );
            if let (Some(id), Some(at)) = (
                d.ident("deployment_id", &mut is),
                d.time("active_from", &mut is),
            ) {
                if deployments.iter().any(|(t, n)| *t == at || n == id) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        o.item("deployments", i),
                        "each deployment needs its own identifier and its own activation instant",
                    ));
                } else {
                    deployments.push((at, id.to_owned()));
                }
            }
        }
    }
    deployments.sort();
    let window = o.nullable("window", &mut is, |w, is| {
        let wo = Obj::open(w, &o.at("window"), &["start", "end"], is);
        let (s, e) = (wo.time("start", is), wo.time("end", is));
        match (s, e) {
            (Some(s), Some(e)) if e > s => Some((s, e)),
            (Some(_), Some(_)) => {
                is.push(Issue::new(
                    Code::InvalidValue,
                    wo.at("end"),
                    "the window is half-open [start, end): end must be after start",
                ));
                None
            }
            _ => None,
        }
    });
    let mut out_events = Vec::new();
    let mut seen: Vec<&str> = Vec::new();
    let (mut usable, mut unusable, mut attributed, mut inside, mut outside) =
        (0u64, 0u64, 0u64, 0u64, 0u64);
    if let Some(items) = o.array("events", &mut is) {
        for (i, item) in items.iter().enumerate() {
            let path = o.item("events", i);
            let e = Obj::open(
                item,
                &path,
                &["event_id", "captured_at", "received_at"],
                &mut is,
            );
            let id = e.ident("event_id", &mut is);
            let received_text = e.str("received_at", &mut is);
            let received = e.time("received_at", &mut is);
            if let Some(id) = id {
                if seen.contains(&id) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        e.at("event_id"),
                        format!("event {id:?} appears twice in the batch"),
                    ));
                }
                seen.push(id);
            }
            let (Some(id), Some(received), Some(received_text)) = (id, received, received_text)
            else {
                continue;
            };
            let mut quality: Vec<Reason> = Vec::new();
            let (captured_raw, event_time) = match e.get("captured_at") {
                None | Some(Value::Null) => {
                    quality.push(Reason::new("missing_event_time"));
                    (Value::Null, None)
                }
                Some(Value::Str(s)) => match epoch_seconds(s) {
                    Some(t) => (s.clone().into(), Some((t, s.clone()))),
                    None => {
                        quality.push(Reason::new("invalid_event_time").with("found", s.clone()));
                        (s.clone().into(), None)
                    }
                },
                Some(other) => {
                    quality.push(
                        Reason::new("invalid_event_time").with("found_type", other.type_name()),
                    );
                    (Value::Null, None)
                }
            };
            let event_time = match event_time {
                Some((t, _)) if t > received => {
                    quality
                        .push(Reason::new("captured_after_received").with("skew_s", t - received));
                    None
                }
                other => other,
            };
            let (ordering, deployment, attribution, win) = match &event_time {
                None => {
                    unusable += 1;
                    ("unusable", Value::Null, "unusable_event_time", Value::Null)
                }
                Some((t, _)) => {
                    usable += 1;
                    let dep = deployments.iter().rev().find(|(from, _)| from <= t);
                    let (dep_v, attr) = match dep {
                        Some((_, d)) => {
                            attributed += 1;
                            (Value::from(d.clone()), "capture_time")
                        }
                        None => (Value::Null, "before_first_deployment"),
                    };
                    let w = match window {
                        Some((s, end)) if *t >= s && *t < end => {
                            inside += 1;
                            "inside".into()
                        }
                        Some(_) => {
                            outside += 1;
                            "outside".into()
                        }
                        None => Value::Null,
                    };
                    ("usable", dep_v, attr, w)
                }
            };
            out_events.push(obj([
                ("event_id", id.into()),
                ("captured_at", captured_raw),
                ("event_time", event_time.map(|(_, s)| s).into()),
                ("received_at", received_text.into()),
                ("ordering", ordering.into()),
                ("deployment_id", deployment),
                ("attribution", attribution.into()),
                ("window", win),
                ("quality", reasons_value(&quality)),
            ]));
        }
    }
    finish("invalid event batch", is)?;
    let received = usable + unusable;
    Ok(obj([
        ("schema", NORMALIZATION_SCHEMA.into()),
        ("source", source.unwrap_or_default().into()),
        (
            "counts",
            obj([
                ("received", received.into()),
                ("usable_for_ordering", usable.into()),
                ("unusable_for_ordering", unusable.into()),
                ("attributed", attributed.into()),
                ("unattributed", (received - attributed).into()),
                (
                    "in_window",
                    if window.is_some() {
                        inside.into()
                    } else {
                        Value::Null
                    },
                ),
                (
                    "outside_window",
                    if window.is_some() {
                        outside.into()
                    } else {
                        Value::Null
                    },
                ),
            ]),
        ),
        ("events", Value::Array(out_events)),
    ]))
}

// ── series (batch path) ──────────────────────────────────────────────────────────────────────────

/// Per-window status letter in a series result: `m` measured, `z` zero traffic, `i` incomplete.
pub fn series_letter(requests_delta: Option<u64>, errors_delta: Option<u64>) -> u8 {
    match (requests_delta, errors_delta) {
        (Some(r), Some(e)) if e <= r => {
            if r == 0 {
                b'z'
            } else {
                b'm'
            }
        }
        _ => b'i',
    }
}

/// Project a series of samples `[time, requests, errors]` into consecutive windows.
pub fn project_series(v: &Value) -> Result<Value> {
    require_schema(v, SERIES_SCHEMA)?;
    let mut is: Vec<Issue> = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "signal", "as_of", "freshness", "samples"],
        &mut is,
    );
    let signal = o.ident("signal", &mut is);
    let as_of = o.time("as_of", &mut is);
    let as_of_text = o.str("as_of", &mut is);
    let profile = o
        .req("freshness", &mut is)
        .and_then(|f| FreshnessProfile::read(f, &o.at("freshness"), &mut is));
    let samples = o.nonempty("samples", &mut is);
    finish("invalid series", std::mem::take(&mut is))?;
    let (Some(signal), Some(as_of), Some(as_of_text), Some(profile), Some(samples)) =
        (signal, as_of, as_of_text, profile, samples)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let mut parsed: Vec<(i64, u64, u64)> = Vec::with_capacity(samples.len());
    for (i, s) in samples.iter().enumerate() {
        let path = o.item("samples", i);
        let row = match s.as_array() {
            Some([Value::Str(t), Value::Int(r), Value::Int(e)]) if *r >= 0 && *e >= 0 => {
                epoch_seconds(t).map(|t| (t, r.unsigned_abs(), e.unsigned_abs()))
            }
            _ => None,
        };
        match row {
            Some(row) => {
                if parsed.last().is_some_and(|p| p.0 >= row.0) {
                    return Err(Error::at(
                        Code::InvalidValue,
                        path,
                        "sample times must be strictly increasing",
                    ));
                }
                parsed.push(row);
            }
            None => {
                return Err(Error::at(
                    Code::InvalidValue,
                    path,
                    "a sample is [\"YYYY-MM-DDTHH:MM:SSZ\", requests >= 0, errors >= 0]",
                ))
            }
        }
    }
    let n = parsed.len() - 1;
    let mut status = Vec::with_capacity(n);
    let mut req = Vec::with_capacity(n);
    let mut err = Vec::with_capacity(n);
    let (mut measured, mut zero, mut incomplete) = (0u64, 0u64, 0u64);
    for w in parsed.windows(2) {
        let (a, b) = (w[0], w[1]);
        let rd = b.1.checked_sub(a.1);
        let ed = b.2.checked_sub(a.2);
        let letter = series_letter(rd, ed);
        match letter {
            b'm' => measured += 1,
            b'z' => zero += 1,
            _ => incomplete += 1,
        }
        status.push(letter);
        if letter == b'i' {
            req.push(Value::Null);
            err.push(Value::Null);
        } else {
            req.push(rd.into());
            err.push(ed.into());
        }
    }
    let last = parsed[parsed.len() - 1].0;
    let age = as_of - last;
    let f = classify(Some(age), profile.max_age_s);
    Ok(obj([
        ("schema", SERIES_RESULT_SCHEMA.into()),
        ("signal", signal.into()),
        ("as_of", as_of_text.into()),
        ("freshness_profile", profile.to_value()),
        ("windows", n.into()),
        (
            "counts",
            obj([
                ("measured", measured.into()),
                ("zero_traffic", zero.into()),
                ("incomplete", incomplete.into()),
            ]),
        ),
        (
            "status",
            String::from_utf8(status).unwrap_or_default().into(),
        ),
        ("requests", Value::Array(req)),
        ("errors", Value::Array(err)),
        (
            "latest",
            obj([
                ("age_s", if age >= 0 { age.into() } else { Value::Null }),
                ("freshness", f.as_str().into()),
            ]),
        ),
    ]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inclusive_freshness_boundary() {
        assert_eq!(classify(Some(30), 30), Freshness::Fresh);
        assert_eq!(classify(Some(31), 30), Freshness::Stale);
        assert_eq!(classify(Some(0), 0), Freshness::Fresh);
        assert_eq!(classify(Some(-1), 30), Freshness::Unknown);
        assert_eq!(classify(None, 30), Freshness::Unknown);
    }

    #[test]
    fn series_letters() {
        assert_eq!(series_letter(Some(100), Some(2)), b'm');
        assert_eq!(series_letter(Some(0), Some(0)), b'z');
        assert_eq!(series_letter(None, Some(0)), b'i');
        assert_eq!(series_letter(Some(1), Some(2)), b'i');
    }
}
