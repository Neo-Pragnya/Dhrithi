//! `DHR-SLO`: service-level evaluation from counts, with three separate result types.
//!
//! - **Production window coverage** ([`evaluate_window`], [`evaluate_alert`], [`evaluate_series`]):
//!   the eligibility cohort and good-event definition are pinned by id, version and digest; bad
//!   and eligible counts are kept; the burn rate is the exact ratio `(bad / eligible) / (1 - objective)`;
//!   zero eligible requests give `insufficient_traffic` and no number. A multi-window alert policy
//!   is versioned and decides from both windows' breaches (`threshold <= burn` is a breach).
//! - **Experiment stop condition** ([`evaluate_experiment`]): an offline fault experiment over
//!   frozen cohorts stops at its declared miss count and reports the cohort actually exposed.
//! - **Offline fixture quality** ([`evaluate_fixtures`]): a set of CI fixture verdicts, labelled as
//!   a release property and never as a production SLO.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{content_digest, obj, Value};
use crate::signals::{finish, reasons_value, require_schema, Obj, Ratio, Reason};
use crate::verdict::{self, Check, CheckStatus};
use std::collections::BTreeMap;

/// Request schema of [`evaluate_window`].
pub const WINDOW_SCHEMA: &str = "dhrithi.slo-window/1";
/// Result schema of [`evaluate_window`].
pub const WINDOW_RESULT_SCHEMA: &str = "dhrithi.slo-window-result/1";
/// Request schema of [`evaluate_alert`].
pub const ALERT_SCHEMA: &str = "dhrithi.slo-alert/1";
/// Result schema of [`evaluate_alert`].
pub const ALERT_RESULT_SCHEMA: &str = "dhrithi.slo-alert-result/1";
/// Request schema of [`evaluate_experiment`].
pub const EXPERIMENT_SCHEMA: &str = "dhrithi.slo-experiment/1";
/// Result schema of [`evaluate_experiment`].
pub const EXPERIMENT_RESULT_SCHEMA: &str = "dhrithi.slo-experiment-result/1";
/// Request schema of [`evaluate_fixtures`].
pub const FIXTURES_SCHEMA: &str = "dhrithi.slo-fixtures/1";
/// Result schema of [`evaluate_fixtures`].
pub const FIXTURES_RESULT_SCHEMA: &str = "dhrithi.slo-fixture-quality/1";
/// Request schema of [`evaluate_series`].
pub const SERIES_SCHEMA: &str = "dhrithi.slo-series/1";
/// Result schema of [`evaluate_series`].
pub const SERIES_RESULT_SCHEMA: &str = "dhrithi.slo-series-result/1";

/// A pinned SLI definition: who is eligible and what a good event is, by id and version.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Definition {
    /// SLI identifier.
    pub sli_id: String,
    /// Definition version (a changed good-event rule is a new version).
    pub version: u64,
    /// SHA-256 of the canonical definition object.
    pub sha256: String,
}

impl Definition {
    fn read(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<Definition> {
        let o = Obj::open(
            v,
            path,
            &["sli_id", "version", "eligibility", "good_event"],
            is,
        );
        let id = o.ident("sli_id", is);
        let ver = o.positive("version", is);
        let _ = o.str("eligibility", is);
        let _ = o.str("good_event", is);
        let sha = content_digest(v).ok();
        Some(Definition {
            sli_id: id?.to_owned(),
            version: ver?,
            sha256: sha?,
        })
    }

    fn to_value(&self) -> Value {
        obj([
            ("sli_id", self.sli_id.clone().into()),
            ("version", self.version.into()),
            ("sha256", self.sha256.clone().into()),
        ])
    }
}

fn read_objective(o: &Obj<'_>, is: &mut Vec<Issue>) -> Option<(Ratio, Ratio)> {
    let r = o.decimal("objective", is)?;
    if r.numerator == 0 || r.numerator >= r.denominator {
        is.push(Issue::new(
            Code::OutOfRange,
            o.at("objective"),
            "the objective is a fraction strictly between 0 and 1, such as \"0.999\"",
        ));
        return None;
    }
    let allowed = Ratio::new(r.denominator - r.numerator, r.denominator)?;
    Some((r, allowed))
}

/// Counts for one window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowCounts {
    window_id: String,
    start: String,
    end: String,
    revision: String,
    sli_id: String,
    sli_version: u64,
    eligible: u64,
    bad: u64,
}

const WINDOW_FIELDS: &[&str] = &[
    "window_id",
    "start",
    "end",
    "revision",
    "sli_id",
    "sli_version",
    "eligible",
    "bad",
];

fn read_window(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<WindowCounts> {
    let o = Obj::open(v, path, WINDOW_FIELDS, is);
    let id = o.ident("window_id", is);
    let (st, en) = (o.time("start", is), o.time("end", is));
    let (st_t, en_t) = (
        o.str("start", &mut Vec::new()),
        o.str("end", &mut Vec::new()),
    );
    let rev = o.ident("revision", is);
    let sli = o.ident("sli_id", is);
    let ver = o.positive("sli_version", is);
    let eligible = o.uint("eligible", is);
    let bad = o.uint("bad", is);
    if let (Some(s), Some(e)) = (st, en) {
        if e <= s {
            is.push(Issue::new(
                Code::InvalidValue,
                o.at("end"),
                "end must be after start",
            ));
        }
    }
    if let (Some(el), Some(b)) = (eligible, bad) {
        if b > el {
            is.push(Issue::new(
                Code::OutOfRange,
                o.at("bad"),
                format!("bad ({b}) exceeds eligible ({el})"),
            ));
        }
    }
    Some(WindowCounts {
        window_id: id?.to_owned(),
        start: st_t?.to_owned(),
        end: en_t?.to_owned(),
        revision: rev?.to_owned(),
        sli_id: sli?.to_owned(),
        sli_version: ver?,
        eligible: eligible?,
        bad: bad?,
    })
}

/// Window status.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WindowStatus {
    /// Eligible requests exist; the burn rate is defined.
    Evaluated,
    /// No eligible request: the burn rate is undefined (never zero).
    InsufficientTraffic,
    /// The counts were taken under another SLI id or version than the pinned definition.
    DefinitionMismatch,
}

impl WindowStatus {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            WindowStatus::Evaluated => "evaluated",
            WindowStatus::InsufficientTraffic => "insufficient_traffic",
            WindowStatus::DefinitionMismatch => "definition_mismatch",
        }
    }
}

struct WindowEval {
    status: WindowStatus,
    burn: Option<Ratio>,
    value: Value,
}

/// Burn rate of `bad` out of `eligible` against the allowed fraction; `None` for zero traffic.
pub fn burn_rate(bad: u64, eligible: u64, allowed: Ratio) -> Option<Ratio> {
    Ratio::new(u128::from(bad), u128::from(eligible))?.checked_div(allowed)
}

fn eval_window(w: &WindowCounts, def: &Definition, allowed: Ratio) -> WindowEval {
    let mut reasons = Vec::new();
    let (status, burn, fraction) = if w.sli_id != def.sli_id || w.sli_version != def.version {
        reasons.push(
            Reason::new("definition_mismatch")
                .with("expected", format!("{}@{}", def.sli_id, def.version))
                .with("found", format!("{}@{}", w.sli_id, w.sli_version)),
        );
        (WindowStatus::DefinitionMismatch, None, None)
    } else if w.eligible == 0 {
        reasons.push(Reason::new("insufficient_traffic").with("eligible", 0i64));
        (WindowStatus::InsufficientTraffic, None, None)
    } else {
        (
            WindowStatus::Evaluated,
            burn_rate(w.bad, w.eligible, allowed),
            Ratio::new(u128::from(w.bad), u128::from(w.eligible)),
        )
    };
    WindowEval {
        status,
        burn,
        value: obj([
            ("window_id", w.window_id.clone().into()),
            ("start", w.start.clone().into()),
            ("end", w.end.clone().into()),
            ("revision", w.revision.clone().into()),
            (
                "counted_under",
                format!("{}@{}", w.sli_id, w.sli_version).into(),
            ),
            (
                "counts",
                obj([
                    ("eligible", w.eligible.into()),
                    ("bad", w.bad.into()),
                    ("good", (w.eligible - w.bad.min(w.eligible)).into()),
                ]),
            ),
            ("status", status.as_str().into()),
            ("bad_fraction", Ratio::opt_value(fraction)),
            ("burn_rate", Ratio::opt_value(burn)),
            ("reasons", reasons_value(&reasons)),
        ]),
    }
}

struct Common {
    def: Definition,
    objective: Ratio,
    allowed: Ratio,
}

fn read_common(o: &Obj<'_>, is: &mut Vec<Issue>) -> Option<Common> {
    let def = o
        .req("definition", is)
        .and_then(|d| Definition::read(d, &o.at("definition"), is));
    let obj_allowed = read_objective(o, is);
    let (objective, allowed) = obj_allowed?;
    Some(Common {
        def: def?,
        objective,
        allowed,
    })
}

fn common_values(c: &Common) -> [(&'static str, Value); 3] {
    [
        ("definition", c.def.to_value()),
        ("objective", c.objective.to_value()),
        ("allowed_fraction", c.allowed.to_value()),
    ]
}

/// Evaluate one production window.
pub fn evaluate_window(v: &Value) -> Result<Value> {
    require_schema(v, WINDOW_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "definition", "objective", "window"],
        &mut is,
    );
    let common = read_common(&o, &mut is);
    let window = o
        .req("window", &mut is)
        .and_then(|w| read_window(w, &o.at("window"), &mut is));
    finish("invalid SLO window request", is)?;
    let (Some(c), Some(w)) = (common, window) else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let e = eval_window(&w, &c.def, c.allowed);
    let [d, ob, al] = common_values(&c);
    Ok(obj([
        ("schema", WINDOW_RESULT_SCHEMA.into()),
        ("result_type", "production_window_coverage".into()),
        d,
        ob,
        al,
        ("window", e.value),
        ("status", e.status.as_str().into()),
        ("burn_rate", Ratio::opt_value(e.burn)),
    ]))
}

/// Multi-window alert condition.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AlertCondition {
    /// The policy's breach requirement is met.
    Firing,
    /// The policy's breach requirement is demonstrably not met.
    Clear,
    /// A window needed for the decision has no defined burn rate.
    InsufficientTraffic,
}

impl AlertCondition {
    /// Wire string.
    pub fn as_str(self) -> &'static str {
        match self {
            AlertCondition::Firing => "firing",
            AlertCondition::Clear => "clear",
            AlertCondition::InsufficientTraffic => "insufficient_traffic",
        }
    }
}

/// Decide from the two windows' breaches (`None` = unknown) under `both` or `either`.
pub fn decide(require_both: bool, short: Option<bool>, long: Option<bool>) -> AlertCondition {
    let all = [short, long];
    if require_both {
        if all.contains(&Some(false)) {
            AlertCondition::Clear
        } else if all.iter().all(|b| *b == Some(true)) {
            AlertCondition::Firing
        } else {
            AlertCondition::InsufficientTraffic
        }
    } else if all.contains(&Some(true)) {
        AlertCondition::Firing
    } else if all.iter().all(|b| *b == Some(false)) {
        AlertCondition::Clear
    } else {
        AlertCondition::InsufficientTraffic
    }
}

/// Evaluate a versioned multi-window alert policy over a short and a long window.
pub fn evaluate_alert(v: &Value) -> Result<Value> {
    require_schema(v, ALERT_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &[
            "schema",
            "definition",
            "objective",
            "policy",
            "short",
            "long",
        ],
        &mut is,
    );
    let common = read_common(&o, &mut is);
    let policy = o.req("policy", &mut is).and_then(|p| {
        let po = Obj::open(
            p,
            &o.at("policy"),
            &[
                "policy_id",
                "version",
                "require",
                "short_threshold",
                "long_threshold",
            ],
            &mut is,
        );
        let id = po.ident("policy_id", &mut is);
        let ver = po.positive("version", &mut is);
        let req = po.one_of("require", &["both", "either"], &mut is);
        let st = po.decimal("short_threshold", &mut is);
        let lt = po.decimal("long_threshold", &mut is);
        let st_text = po.str("short_threshold", &mut Vec::new());
        let lt_text = po.str("long_threshold", &mut Vec::new());
        Some((
            id?.to_owned(),
            ver?,
            req? == "both",
            st?,
            lt?,
            st_text?.to_owned(),
            lt_text?.to_owned(),
        ))
    });
    let short = o
        .req("short", &mut is)
        .and_then(|w| read_window(w, &o.at("short"), &mut is));
    let long = o
        .req("long", &mut is)
        .and_then(|w| read_window(w, &o.at("long"), &mut is));
    finish("invalid SLO alert request", is)?;
    let (Some(c), Some((pid, pver, both, st, lt, st_text, lt_text)), Some(short), Some(long)) =
        (common, policy, short, long)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let se = eval_window(&short, &c.def, c.allowed);
    let le = eval_window(&long, &c.def, c.allowed);
    let breach = |e: &WindowEval, t: Ratio| e.burn.map(|b| b.ge(t));
    let (sb, lb) = (breach(&se, st), breach(&le, lt));
    let condition = decide(both, sb, lb);
    let side = |e: WindowEval, b: Option<bool>, t: String| {
        obj([
            ("window", e.value),
            ("threshold", t.into()),
            ("breach", b.into()),
        ])
    };
    let [d, ob, al] = common_values(&c);
    Ok(obj([
        ("schema", ALERT_RESULT_SCHEMA.into()),
        ("result_type", "production_window_coverage".into()),
        d,
        ob,
        al,
        (
            "policy",
            obj([
                ("policy_id", pid.into()),
                ("version", pver.into()),
                ("require", if both { "both" } else { "either" }.into()),
                ("breach_rule", "threshold <= burn_rate".into()),
            ]),
        ),
        ("short", side(se, sb, st_text)),
        ("long", side(le, lb, lt_text)),
        ("condition", condition.as_str().into()),
    ]))
}

/// Evaluate an offline fault experiment against its stop condition.
pub fn evaluate_experiment(v: &Value) -> Result<Value> {
    require_schema(v, EXPERIMENT_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &[
            "schema",
            "experiment_id",
            "environment",
            "revision",
            "clock",
            "cohorts",
            "stop",
            "observations",
        ],
        &mut is,
    );
    let id = o.ident("experiment_id", &mut is);
    let env = o.one_of("environment", &["offline_fixture"], &mut is);
    let rev = o.ident("revision", &mut is);
    let clock = o.one_of("clock", &["synthetic"], &mut is);
    let max_misses = o.req("stop", &mut is).and_then(|s| {
        let so = Obj::open(s, &o.at("stop"), &["max_misses"], &mut is);
        so.positive("max_misses", &mut is)
    });
    // cohort id → planned request ids, in declared order
    let mut cohorts: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut owner: BTreeMap<String, String> = BTreeMap::new();
    if let Some(items) = o.nonempty("cohorts", &mut is) {
        for (i, item) in items.iter().enumerate() {
            let co = Obj::open(
                item,
                &o.item("cohorts", i),
                &["cohort_id", "requests"],
                &mut is,
            );
            let cid = co.ident("cohort_id", &mut is);
            let reqs = co.idents("requests", &mut is);
            if let (Some(cid), Some(reqs)) = (cid, reqs) {
                if cohorts.contains_key(cid) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        co.at("cohort_id"),
                        format!("cohort {cid:?} is declared twice"),
                    ));
                    continue;
                }
                for r in &reqs {
                    if owner.insert((*r).to_owned(), cid.to_owned()).is_some() {
                        is.push(Issue::new(
                            Code::DuplicateRuleId,
                            co.at("requests"),
                            format!("request {r:?} is planned in two cohorts"),
                        ));
                    }
                }
                cohorts.insert(
                    cid.to_owned(),
                    reqs.iter().map(|s| (*s).to_owned()).collect(),
                );
            }
        }
    }
    let mut observations: Vec<(String, &'static str)> = Vec::new();
    if let Some(items) = o.array("observations", &mut is) {
        for (i, item) in items.iter().enumerate() {
            let oo = Obj::open(
                item,
                &o.item("observations", i),
                &["request_id", "outcome"],
                &mut is,
            );
            let rid = oo.ident("request_id", &mut is);
            let out = oo.one_of("outcome", &["good", "miss"], &mut is);
            if let (Some(rid), Some(out)) = (rid, out) {
                if !owner.contains_key(rid) {
                    is.push(Issue::new(
                        Code::InvalidValue,
                        oo.at("request_id"),
                        format!("request {rid:?} is not in any planned cohort"),
                    ));
                } else if observations.iter().any(|(r, _)| r == rid) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        oo.at("request_id"),
                        format!("request {rid:?} is observed twice"),
                    ));
                } else {
                    observations.push((rid.to_owned(), out));
                }
            }
        }
    }
    finish("invalid experiment record", is)?;
    let (Some(id), Some(env), Some(rev), Some(clock), Some(max_misses)) =
        (id, env, rev, clock, max_misses)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let mut misses = 0u64;
    let mut abort: Option<Value> = None;
    let mut exposed: Vec<&(String, &'static str)> = Vec::new();
    let mut after_stop = 0u64;
    for (k, ob) in observations.iter().enumerate() {
        if abort.is_some() {
            after_stop += 1;
            continue;
        }
        exposed.push(ob);
        if ob.1 == "miss" {
            misses += 1;
            if misses >= max_misses {
                abort = Some(obj([
                    ("reason", "max_misses_reached".into()),
                    ("max_misses", max_misses.into()),
                    ("misses", misses.into()),
                    ("at_request", ob.0.clone().into()),
                    ("after_observations", (k + 1).into()),
                ]));
            }
        }
    }
    let planned_total: usize = cohorts.values().map(Vec::len).sum();
    let by_cohort: BTreeMap<String, Value> = cohorts
        .iter()
        .map(|(cid, planned)| {
            let ex: Vec<&&(String, &str)> = exposed
                .iter()
                .filter(|(r, _)| owner.get(r).is_some_and(|c| c == cid))
                .collect();
            let good = ex.iter().filter(|(_, o)| *o == "good").count();
            let not_exposed: Vec<Value> = planned
                .iter()
                .filter(|p| !exposed.iter().any(|(r, _)| r == *p))
                .map(|p| p.clone().into())
                .collect();
            (
                cid.clone(),
                obj([
                    ("planned", planned.len().into()),
                    ("exposed", ex.len().into()),
                    ("good", good.into()),
                    ("miss", (ex.len() - good).into()),
                    (
                        "exposed_requests",
                        Value::Array(ex.iter().map(|(r, _)| r.clone().into()).collect()),
                    ),
                    ("not_exposed", Value::Array(not_exposed)),
                ]),
            )
        })
        .collect();
    let status = if abort.is_some() {
        "aborted"
    } else if exposed.len() == planned_total {
        "completed"
    } else {
        "incomplete"
    };
    Ok(obj([
        ("schema", EXPERIMENT_RESULT_SCHEMA.into()),
        ("result_type", "experiment_stop_condition".into()),
        ("experiment_id", id.into()),
        ("environment", env.into()),
        ("revision", rev.into()),
        ("clock", clock.into()),
        ("stop_condition", obj([("max_misses", max_misses.into())])),
        ("status", status.into()),
        ("abort", abort.unwrap_or(Value::Null)),
        ("planned", planned_total.into()),
        ("exposed", exposed.len().into()),
        ("truncated", (exposed.len() < planned_total).into()),
        ("observations_after_stop", after_stop.into()),
        ("cohorts", Value::Object(by_cohort)),
    ]))
}

/// Evaluate a set of offline fixture verdicts (a release property, not a production SLO).
pub fn evaluate_fixtures(v: &Value) -> Result<Value> {
    require_schema(v, FIXTURES_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "suite_id", "revision", "cases"],
        &mut is,
    );
    let suite = o.ident("suite_id", &mut is);
    let rev = o.ident("revision", &mut is);
    let mut checks = Vec::new();
    if let Some(items) = o.nonempty("cases", &mut is) {
        for (i, item) in items.iter().enumerate() {
            let c = Obj::open(item, &o.item("cases", i), &["case_id", "verdict"], &mut is);
            let id = c.ident("case_id", &mut is);
            let st = c.one_of("verdict", &["pass", "fail", "unknown"], &mut is);
            if let (Some(id), Some(st)) = (id, st) {
                if checks.iter().any(|ch: &Check| ch.check_id == id) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        c.at("case_id"),
                        format!("case {id:?} appears twice"),
                    ));
                }
                checks.push(Check {
                    check_id: id.to_owned(),
                    status: match st {
                        "pass" => CheckStatus::Pass,
                        "fail" => CheckStatus::Fail,
                        _ => CheckStatus::Unknown,
                    },
                });
            }
        }
    }
    finish("invalid fixture set", is)?;
    let (Some(suite), Some(rev)) = (suite, rev) else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let v = verdict::aggregate(&checks, Vec::new());
    Ok(obj([
        ("schema", FIXTURES_RESULT_SCHEMA.into()),
        ("result_type", "offline_fixture_quality".into()),
        ("suite_id", suite.into()),
        ("revision", rev.into()),
        ("status", v.status.as_str().into()),
        (
            "counts",
            obj([
                ("pass", v.passed.len().into()),
                ("fail", v.failed.len().into()),
                ("unknown", v.missing.len().into()),
                ("total", checks.len().into()),
            ]),
        ),
        ("failed", v.failed.into()),
        ("missing", v.missing.into()),
        ("measures", "release_property".into()),
        ("production_slo", "not_measured".into()),
    ]))
}

/// Batch path: burn rates of many `[eligible, bad]` windows under one definition and objective.
pub fn evaluate_series(v: &Value) -> Result<Value> {
    require_schema(v, SERIES_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &["schema", "definition", "objective", "windows"],
        &mut is,
    );
    let common = read_common(&o, &mut is);
    let windows = o.nonempty("windows", &mut is);
    finish("invalid SLO series", is)?;
    let (Some(c), Some(windows)) = (common, windows) else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let mut burn = Vec::with_capacity(windows.len());
    let mut insufficient = 0u64;
    for (i, w) in windows.iter().enumerate() {
        let pair = match w.as_array() {
            Some([Value::Int(e), Value::Int(b)]) if *e >= 0 && *b >= 0 && b <= e => {
                Some((e.unsigned_abs(), b.unsigned_abs()))
            }
            _ => None,
        };
        let Some((eligible, bad)) = pair else {
            return Err(Error::at(
                Code::InvalidValue,
                o.item("windows", i),
                "a window is [eligible >= 0, bad >= 0] with bad <= eligible",
            ));
        };
        match burn_rate(bad, eligible, c.allowed) {
            Some(r) => burn.push(Value::Str(r.reduced_text())),
            None => {
                insufficient += 1;
                burn.push(Value::Null);
            }
        }
    }
    let [d, ob, al] = common_values(&c);
    Ok(obj([
        ("schema", SERIES_RESULT_SCHEMA.into()),
        ("result_type", "production_window_coverage".into()),
        d,
        ob,
        al,
        ("windows", windows.len().into()),
        ("insufficient_traffic", insufficient.into()),
        ("burn_rate", Value::Array(burn)),
    ]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn four_breach_combinations_under_both_and_either() {
        use AlertCondition::*;
        assert_eq!(decide(true, Some(true), Some(true)), Firing);
        assert_eq!(decide(true, Some(false), Some(true)), Clear);
        assert_eq!(decide(true, Some(true), Some(false)), Clear);
        assert_eq!(decide(true, Some(false), Some(false)), Clear);
        assert_eq!(decide(true, None, Some(true)), InsufficientTraffic);
        assert_eq!(decide(true, None, Some(false)), Clear);
        assert_eq!(decide(false, Some(false), Some(true)), Firing);
        assert_eq!(decide(false, Some(false), Some(false)), Clear);
        assert_eq!(decide(false, None, Some(false)), InsufficientTraffic);
    }

    #[test]
    fn burn_rate_is_exact() {
        let allowed = Ratio::new(1, 1000).unwrap();
        assert_eq!(burn_rate(6, 1000, allowed).unwrap().reduced(), (6, 1));
        assert_eq!(burn_rate(60, 10_000, allowed).unwrap().reduced(), (6, 1));
        assert!(burn_rate(0, 0, allowed).is_none());
        assert_eq!(burn_rate(0, 5, allowed).unwrap().reduced(), (0, 1));
    }
}
