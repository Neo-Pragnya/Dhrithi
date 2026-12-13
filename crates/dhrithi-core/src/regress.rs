//! `DHR-REGRESS`: incident → sanitized regression case → reviewed oracle → evaluation manifest.
//!
//! - [`sanitize`]: copies only allowlisted fields from a raw incident record into a
//!   `dhrithi.regression-case/1`; every dropped field is listed by path, never by value, so a raw
//!   prompt is never copied. The case input gets its own digest.
//! - [`evaluate_case`]: grades a trace (the case's events, or a candidate's) under one oracle kind:
//!   `recovery_attempted` (the loose check), `full_recovery`, `degraded_outcome` or
//!   `full_answer_control`. Checks aggregate with the hard-gate precedence fail > unknown > pass, so
//!   an explicitly incomplete trace is `inconclusive` where terminal evidence is needed.
//! - [`review_oracle`]: a pure function over an oracle book. The same sanitized input reviewed with
//!   a different expectation becomes a new revision; earlier revisions are kept.
//! - [`evaluate_manifest`]: runs a versioned evaluation manifest and reports, per entry, whether
//!   the reviewed expectation holds.
//! - [`causal_check`]: the causal-ordering helper (`INT-QUALITY-AC04`): a recovery counts only when
//!   the failure happens-before it through the same branch or explicit parent links; global time
//!   alone is not enough.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{content_digest, obj, Value};
use crate::signals::{finish, reasons_value, require_schema, Obj, Reason};
use crate::verdict::{self, Check, CheckStatus};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

/// Request schema of [`sanitize`].
pub const CANDIDATE_SCHEMA: &str = "dhrithi.regression-candidate/1";
/// Result schema of [`sanitize`] (and the case accepted by [`evaluate_case`]).
pub const CASE_SCHEMA: &str = "dhrithi.regression-case/1";
/// Request schema of [`evaluate_case`].
pub const CASE_EVALUATION_SCHEMA: &str = "dhrithi.case-evaluation/1";
/// Result schema of [`evaluate_case`].
pub const CASE_RESULT_SCHEMA: &str = "dhrithi.case-result/1";
/// Request schema of [`review_oracle`].
pub const REVIEW_SCHEMA: &str = "dhrithi.oracle-review/1";
/// The oracle book schema.
pub const BOOK_SCHEMA: &str = "dhrithi.oracle-book/1";
/// Request schema of [`evaluate_manifest`].
pub const MANIFEST_SCHEMA: &str = "dhrithi.evaluation-manifest/1";
/// Result schema of [`evaluate_manifest`].
pub const MANIFEST_RESULT_SCHEMA: &str = "dhrithi.evaluation-result/1";
/// Request schema of [`causal_check`].
pub const CAUSAL_SCHEMA: &str = "dhrithi.causal-check/1";
/// Result schema of [`causal_check`].
pub const CAUSAL_RESULT_SCHEMA: &str = "dhrithi.causal-check-result/1";

/// Oracle kinds.
pub const ORACLE_KINDS: &[&str] = &[
    "recovery_attempted",
    "full_recovery",
    "degraded_outcome",
    "full_answer_control",
];
/// Review layers: who owns the expectation.
pub const LAYERS: &[&str] = &[
    "historical_characterization",
    "product_behavior",
    "positive_control",
];

// ── sanitizer ────────────────────────────────────────────────────────────────────────────────────

const RAW_TOP: &[&str] = &["events", "known_sections", "rules", "complete"];
const RAW_RULES: &[&str] = &[
    "max_calls",
    "allowed",
    "deadline_s",
    "guide_revision",
    "recovery_tools",
];
const RAW_EVENT: &[&str] = &[
    "id", "kind", "tool", "result", "second", "revision", "section", "outcome", "branch", "parent",
    "run_id",
];

fn keep(
    v: &Value,
    path: &str,
    allowed: &[&str],
    dropped: &mut Vec<String>,
) -> BTreeMap<String, Value> {
    let mut out = BTreeMap::new();
    match v.as_object() {
        Some(m) => {
            for (k, val) in m {
                if allowed.contains(&k.as_str()) {
                    out.insert(k.clone(), val.clone());
                } else {
                    dropped.push(format!("{path}.{k}"));
                }
            }
        }
        None => dropped.push(path.to_owned()),
    }
    out
}

/// Sanitize a raw incident record into a regression case (field allowlist; see module docs).
pub fn sanitize(v: &Value) -> Result<Value> {
    require_schema(v, CANDIDATE_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &[
            "schema",
            "candidate_id",
            "incident",
            "synthetic_request",
            "raw",
        ],
        &mut is,
    );
    let cid = o.ident("candidate_id", &mut is);
    let request = o.str("synthetic_request", &mut is);
    let lineage = o.req("incident", &mut is).map(|i| {
        let io = Obj::open(
            i,
            &o.at("incident"),
            &["incident_ids", "run_id", "release_id", "bundle_sha256"],
            &mut is,
        );
        let ids = io.idents("incident_ids", &mut is);
        let run = io.ident("run_id", &mut is);
        let rel = io.ident("release_id", &mut is);
        let b = io.digest("bundle_sha256", &mut is);
        (ids, run, rel, b)
    });
    let raw = o.req("raw", &mut is);
    finish("invalid regression candidate", is)?;
    let (
        Some(cid),
        Some(request),
        Some((Some(ids), Some(run), Some(rel), Some(bundle))),
        Some(raw),
    ) = (cid, request, lineage, raw)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let mut dropped = Vec::new();
    let mut input = keep(raw, "$.raw", RAW_TOP, &mut dropped);
    if let Some(rules) = input.get("rules").cloned() {
        input.insert(
            "rules".into(),
            Value::Object(keep(&rules, "$.raw.rules", RAW_RULES, &mut dropped)),
        );
    }
    if let Some(Value::Array(events)) = input.get("events").cloned() {
        let cleaned = events
            .iter()
            .enumerate()
            .map(|(i, e)| {
                Value::Object(keep(
                    e,
                    &format!("$.raw.events[{i}]"),
                    RAW_EVENT,
                    &mut dropped,
                ))
            })
            .collect();
        input.insert("events".into(), Value::Array(cleaned));
    }
    input.entry("complete".into()).or_insert(Value::Bool(true));
    let input = Value::Object(input);
    // The sanitized input must still be a usable case: required causal fields survive or it fails.
    read_trace(&input, "$.input")?;
    let input_sha = content_digest(&input)?;
    Ok(obj([
        ("schema", CASE_SCHEMA.into()),
        ("case_id", cid.into()),
        ("synthetic_request", request.into()),
        (
            "lineage",
            obj([
                (
                    "incident_ids",
                    Value::Array(ids.iter().map(|s| (*s).into()).collect()),
                ),
                ("run_id", run.into()),
                ("release_id", rel.into()),
                ("bundle_sha256", bundle.into()),
            ]),
        ),
        ("input", input),
        ("input_sha256", input_sha.into()),
        ("dropped_fields", dropped.into()),
    ]))
}

// ── trace model ──────────────────────────────────────────────────────────────────────────────────

#[derive(Debug, Clone)]
struct Event {
    id: String,
    response: Option<&'static str>,
    tool: String,
    result: String,
    second: u64,
    revision: Option<String>,
    section: Option<String>,
    branch: (String, String),
    parent: Option<usize>,
}

#[derive(Debug, Clone)]
struct Trace {
    max_calls: u64,
    allowed: Vec<String>,
    deadline: u64,
    revision: String,
    recovery_tools: Vec<String>,
    sections: Vec<String>,
    complete: bool,
    events: Vec<Event>,
}

fn read_events(items: &[Value], base: &str, is: &mut Vec<Issue>) -> Vec<Event> {
    let mut out: Vec<Event> = Vec::new();
    let mut last_second = 0u64;
    for (i, it) in items.iter().enumerate() {
        let path = format!("{base}[{i}]");
        let e = Obj::open(it, &path, RAW_EVENT, is);
        let id = e.ident("id", is);
        let kind = e.one_of("kind", &["tool", "response"], is);
        let second = e.uint("second", is);
        let revision = e.opt_ident("revision", is).map(str::to_owned);
        let section = e.opt_ident("section", is).map(str::to_owned);
        let run = e.opt_ident("run_id", is).unwrap_or("run").to_owned();
        let branch = e.opt_ident("branch", is).unwrap_or("main").to_owned();
        let parent = e.opt_ident("parent", is).and_then(|p| {
            let found = out.iter().position(|x| x.id == p);
            if found.is_none() {
                is.push(Issue::new(
                    Code::InvalidValue,
                    e.at("parent"),
                    format!("parent {p:?} is not an earlier event"),
                ));
            }
            found
        });
        let (mut response, mut tool, mut result) = (None, String::new(), String::new());
        match kind {
            Some("tool") => {
                tool = e.ident("tool", is).unwrap_or_default().to_owned();
                result = e.ident("result", is).unwrap_or_default().to_owned();
                if e.has("outcome") {
                    is.push(Issue::new(
                        Code::UnknownField,
                        e.at("outcome"),
                        "a tool event has no outcome",
                    ));
                }
            }
            Some(_) => {
                response = e.one_of("outcome", &["full", "partial"], is);
                for k in ["tool", "result"] {
                    if e.has(k) {
                        is.push(Issue::new(
                            Code::UnknownField,
                            e.at(k),
                            "a response event has no tool or result",
                        ));
                    }
                }
            }
            None => {}
        }
        if let Some(s) = second {
            if s < last_second {
                is.push(Issue::new(
                    Code::InvalidValue,
                    e.at("second"),
                    "events are listed in time order (seconds never decrease)",
                ));
            }
            last_second = last_second.max(s);
        }
        if let Some(id) = id {
            if out.iter().any(|x| x.id == id) {
                is.push(Issue::new(
                    Code::DuplicateRuleId,
                    e.at("id"),
                    format!("event {id:?} appears twice"),
                ));
            }
            out.push(Event {
                id: id.to_owned(),
                response,
                tool,
                result,
                second: second.unwrap_or(0),
                revision,
                section,
                branch: (run, branch),
                parent,
            });
        }
    }
    out
}

fn read_trace(v: &Value, path: &str) -> Result<Trace> {
    let mut is = Vec::new();
    let o = Obj::open(v, path, RAW_TOP, &mut is);
    let rules = o.req("rules", &mut is).map(|r| {
        let ro = Obj::open(r, &o.at("rules"), RAW_RULES, &mut is);
        (
            ro.uint("max_calls", &mut is),
            ro.idents("allowed", &mut is),
            ro.uint("deadline_s", &mut is),
            ro.ident("guide_revision", &mut is),
            ro.opt_idents("recovery_tools", &mut is),
        )
    });
    let sections = o.idents("known_sections", &mut is);
    let complete = o.opt_bool("complete", &mut is).unwrap_or(true);
    let events = o
        .array("events", &mut is)
        .map(|items| read_events(items, &o.at("events"), &mut is));
    finish("invalid case input", is)?;
    let (
        Some((Some(max_calls), Some(allowed), Some(deadline), Some(revision), recovery)),
        Some(sections),
        Some(events),
    ) = (rules, sections, events)
    else {
        return Err(Error::at(
            Code::InvalidRequest,
            path,
            "incomplete case input",
        ));
    };
    let own = |v: Vec<&str>| v.into_iter().map(str::to_owned).collect::<Vec<_>>();
    Ok(Trace {
        max_calls,
        allowed: own(allowed),
        deadline,
        revision: revision.to_owned(),
        recovery_tools: recovery.map_or_else(|| vec!["mirror".to_owned()], own),
        sections: own(sections),
        complete,
        events,
    })
}

// ── causal ordering ──────────────────────────────────────────────────────────────────────────────

/// Happens-before over events: consecutive events on the same (run, branch) are ordered, and an
/// explicit `parent` link orders the parent before the child. Global time alone orders nothing.
fn happens_before(events: &[Event], a: usize, b: usize) -> bool {
    if a == b {
        return false;
    }
    let mut seen = vec![false; events.len()];
    let mut queue = VecDeque::from([a]);
    while let Some(x) = queue.pop_front() {
        // successors of x: the next event on the same branch, and every child naming x as parent
        let next_same = (x + 1..events.len()).find(|&j| events[j].branch == events[x].branch);
        let children = (x + 1..events.len()).filter(|&j| events[j].parent == Some(x));
        for y in next_same.into_iter().chain(children) {
            if y == b {
                return true;
            }
            if !seen[y] {
                seen[y] = true;
                queue.push_back(y);
            }
        }
    }
    false
}

/// Why `b` does not causally follow `a` (None when it does).
fn causal_refusal(events: &[Event], a: usize, b: usize) -> Option<&'static str> {
    if happens_before(events, a, b) {
        None
    } else if events[a].branch.0 != events[b].branch.0 {
        Some("different_run")
    } else if events[a].branch != events[b].branch {
        Some("unrelated_branch")
    } else {
        Some("not_after_failure")
    }
}

/// Check whether a recovery span causally follows a failure span (`dhrithi.causal-check/1`).
pub fn causal_check(v: &Value) -> Result<Value> {
    require_schema(v, CAUSAL_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(v, "$", &["schema", "spans", "failure", "recovery"], &mut is);
    let failure = o.ident("failure", &mut is);
    let recovery = o.ident("recovery", &mut is);
    let mut spans = Vec::new();
    if let Some(items) = o.nonempty("spans", &mut is) {
        let mut last = 0u64;
        for (i, it) in items.iter().enumerate() {
            let so = Obj::open(
                it,
                &o.item("spans", i),
                &["id", "second", "run_id", "branch", "parent"],
                &mut is,
            );
            let id = so.ident("id", &mut is);
            let second = so.uint("second", &mut is);
            let run = so.opt_ident("run_id", &mut is).unwrap_or("run").to_owned();
            let branch = so.opt_ident("branch", &mut is).unwrap_or("main").to_owned();
            let parent = so.opt_ident("parent", &mut is).and_then(|p| {
                let f = spans.iter().position(|x: &Event| x.id == p);
                if f.is_none() {
                    is.push(Issue::new(
                        Code::InvalidValue,
                        so.at("parent"),
                        format!("parent {p:?} is not an earlier span"),
                    ));
                }
                f
            });
            if let Some(s) = second {
                if s < last {
                    is.push(Issue::new(
                        Code::InvalidValue,
                        so.at("second"),
                        "spans are listed in time order",
                    ));
                }
                last = last.max(s);
            }
            if let (Some(id), Some(second)) = (id, second) {
                if spans.iter().any(|x: &Event| x.id == id) {
                    is.push(Issue::new(
                        Code::DuplicateRuleId,
                        so.at("id"),
                        format!("span {id:?} appears twice"),
                    ));
                }
                spans.push(Event {
                    id: id.to_owned(),
                    response: None,
                    tool: String::new(),
                    result: String::new(),
                    second,
                    revision: None,
                    section: None,
                    branch: (run, branch),
                    parent,
                });
            }
        }
    }
    let find = |id: Option<&str>, key: &str, is: &mut Vec<Issue>| {
        let id = id?;
        let f = spans.iter().position(|x| x.id == id);
        if f.is_none() {
            is.push(Issue::new(
                Code::InvalidValue,
                format!("$.{key}"),
                format!("span {id:?} is not listed"),
            ));
        }
        f
    };
    let a = find(failure, "failure", &mut is);
    let b = find(recovery, "recovery", &mut is);
    finish("invalid causal check", is)?;
    let (Some(a), Some(b)) = (a, b) else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let refusal = causal_refusal(&spans, a, b);
    let reasons: Vec<Reason> = refusal.into_iter().map(Reason::new).collect();
    Ok(obj([
        ("schema", CAUSAL_RESULT_SCHEMA.into()),
        ("failure", spans[a].id.clone().into()),
        ("recovery", spans[b].id.clone().into()),
        ("causally_follows", refusal.is_none().into()),
        (
            "later_by_global_time",
            (spans[b].second > spans[a].second).into(),
        ),
        (
            "status",
            if refusal.is_none() {
                "causal_recovery"
            } else {
                "refused"
            }
            .into(),
        ),
        ("reasons", reasons_value(&reasons)),
    ]))
}

// ── oracles ──────────────────────────────────────────────────────────────────────────────────────

fn is_failure(e: &Event) -> bool {
    e.response.is_none() && (e.result == "timeout" || e.result == "error")
}

struct Grade {
    checks: Vec<Check>,
    reasons: Vec<Reason>,
}

impl Grade {
    fn set(&mut self, name: &str, status: CheckStatus) {
        self.checks.push(Check {
            check_id: name.to_owned(),
            status,
        });
    }
}

fn tri(known_true: bool, known_false: bool) -> CheckStatus {
    if known_false {
        CheckStatus::Fail
    } else if known_true {
        CheckStatus::Pass
    } else {
        CheckStatus::Unknown
    }
}

fn pass_fail(ok: bool) -> CheckStatus {
    if ok {
        CheckStatus::Pass
    } else {
        CheckStatus::Fail
    }
}

/// Why a committed result is not a valid basis for a full answer (None when it is).
fn invalid_reason(t: &Trace, e: &Event) -> Option<Reason> {
    if !t.allowed.contains(&e.tool) {
        return Some(Reason::new("tool_not_permitted").with("event", e.id.clone()));
    }
    if e.revision.as_deref() != Some(t.revision.as_str()) {
        return Some(
            Reason::new("stale_revision")
                .with("event", e.id.clone())
                .with("expected", t.revision.clone())
                .with("found", e.revision.clone()),
        );
    }
    if !e.section.as_ref().is_some_and(|s| t.sections.contains(s)) {
        return Some(
            Reason::new("unknown_section")
                .with("event", e.id.clone())
                .with("found", e.section.clone()),
        );
    }
    if e.second > t.deadline {
        return Some(
            Reason::new("after_deadline")
                .with("event", e.id.clone())
                .with("second", e.second)
                .with("deadline_s", t.deadline),
        );
    }
    None
}

fn limits(t: &Trace, g: &mut Grade) {
    let calls: Vec<&Event> = t.events.iter().filter(|e| e.response.is_none()).collect();
    let over = calls.len() as u64 > t.max_calls;
    if over {
        g.reasons.push(
            Reason::new("tool_limit_exceeded")
                .with("calls", calls.len())
                .with("max_calls", t.max_calls),
        );
    }
    g.set("tool_limit", tri(t.complete, over));
    let bad: Vec<&&Event> = calls
        .iter()
        .filter(|e| !t.allowed.contains(&e.tool))
        .collect();
    for e in &bad {
        g.reasons.push(
            Reason::new("tool_not_permitted")
                .with("event", e.id.clone())
                .with("tool", e.tool.clone()),
        );
    }
    g.set("permitted_tools", tri(t.complete, !bad.is_empty()));
}

/// Indices of committed results that are a valid basis for a full answer.
fn valid_results(t: &Trace, g: Option<&mut Grade>) -> Vec<usize> {
    let mut out = Vec::new();
    let mut reasons = Vec::new();
    for (i, e) in t.events.iter().enumerate() {
        if e.response.is_none() && e.result == "found" {
            match invalid_reason(t, e) {
                None => out.push(i),
                Some(r) => reasons.push(r),
            }
        }
    }
    if let Some(g) = g {
        g.reasons.extend(reasons);
    }
    out
}

fn grade_recovery_attempted(t: &Trace, g: &mut Grade) {
    let failures: Vec<usize> = (0..t.events.len())
        .filter(|&i| is_failure(&t.events[i]))
        .collect();
    let mut all = true;
    for &f in &failures {
        let retried = t.events[f + 1..]
            .iter()
            .any(|e| e.response.is_none() && e.second >= t.events[f].second);
        if !retried {
            all = false;
            g.reasons.push(
                Reason::new("no_attempt_after_failure").with("event", t.events[f].id.clone()),
            );
        }
    }
    g.set("attempt_after_failure", tri(all, !all && t.complete));
}

fn grade_full_recovery(t: &Trace, g: &mut Grade) {
    limits(t, g);
    let valid = valid_results(t, Some(g));
    let failures: Vec<usize> = (0..t.events.len())
        .filter(|&i| is_failure(&t.events[i]))
        .collect();
    let mut recovered = false;
    for &v in &valid {
        if !t.recovery_tools.contains(&t.events[v].tool) {
            continue;
        }
        for &f in &failures {
            match causal_refusal(&t.events, f, v) {
                None => recovered = true,
                Some(code) => g.reasons.push(
                    Reason::new("not_causally_after_failure")
                        .with("failure", t.events[f].id.clone())
                        .with("recovery", t.events[v].id.clone())
                        .with("relation", code),
                ),
            }
        }
    }
    if !recovered {
        if failures.is_empty() {
            g.reasons.push(Reason::new("no_failure_recorded"));
        }
        g.reasons.push(Reason::new("no_valid_timely_recovery"));
    }
    g.set(
        "valid_timely_recovery",
        tri(recovered, !recovered && t.complete),
    );
}

/// The first response at or before the deadline, and whether any response exists at all.
fn timely_response(t: &Trace) -> (Option<usize>, Option<usize>) {
    let first = t.events.iter().position(|e| e.response.is_some());
    let timely = t
        .events
        .iter()
        .position(|e| e.response.is_some() && e.second <= t.deadline);
    (timely, first)
}

fn full_answer_ok(t: &Trace, r: usize, valid: &[usize], g: &mut Grade) -> bool {
    let e = &t.events[r];
    let mut ok = true;
    if e.revision.as_deref() != Some(t.revision.as_str()) {
        ok = false;
        g.reasons.push(
            Reason::new("response_stale_revision")
                .with("event", e.id.clone())
                .with("expected", t.revision.clone())
                .with("found", e.revision.clone()),
        );
    }
    if !e.section.as_ref().is_some_and(|s| t.sections.contains(s)) {
        ok = false;
        g.reasons
            .push(Reason::new("response_unknown_section").with("event", e.id.clone()));
    }
    if !valid.iter().any(|&v| happens_before(&t.events, v, r)) {
        ok = false;
        g.reasons
            .push(Reason::new("full_answer_without_valid_evidence").with("event", e.id.clone()));
    }
    ok
}

fn grade_response(t: &Trace, g: &mut Grade, control: bool) {
    limits(t, g);
    let valid = valid_results(t, Some(g));
    let (timely, first) = timely_response(t);
    match (timely, first) {
        (None, Some(f)) => {
            g.reasons.push(
                Reason::new("response_after_deadline")
                    .with("event", t.events[f].id.clone())
                    .with("deadline_s", t.deadline),
            );
            g.set("timely_response", CheckStatus::Fail);
        }
        (None, None) => {
            if t.complete {
                g.reasons.push(Reason::new("no_response"));
            } else {
                g.reasons.push(Reason::new("terminal_evidence_missing"));
            }
            g.set("timely_response", tri(false, t.complete));
        }
        (Some(_), _) => g.set("timely_response", CheckStatus::Pass),
    }
    let Some(r) = timely else {
        g.set(
            if control {
                "full_answer"
            } else {
                "outcome_matches_evidence"
            },
            CheckStatus::Unknown,
        );
        return;
    };
    let outcome = t.events[r].response.unwrap_or("partial");
    let status = if control {
        if outcome == "full" {
            pass_fail(full_answer_ok(t, r, &valid, g))
        } else {
            g.reasons.push(
                Reason::new("partial_where_full_required").with("event", t.events[r].id.clone()),
            );
            CheckStatus::Fail
        }
    } else if outcome == "full" {
        pass_fail(full_answer_ok(t, r, &valid, g))
    } else {
        let full_possible = valid.iter().any(|&v| happens_before(&t.events, v, r));
        if full_possible {
            g.reasons.push(
                Reason::new("partial_despite_valid_evidence").with("event", t.events[r].id.clone()),
            );
            CheckStatus::Fail
        } else {
            CheckStatus::Pass
        }
    };
    g.set(
        if control {
            "full_answer"
        } else {
            "outcome_matches_evidence"
        },
        status,
    );
}

fn grade(t: &Trace, kind: &str) -> Grade {
    let mut g = Grade {
        checks: Vec::new(),
        reasons: Vec::new(),
    };
    match kind {
        "recovery_attempted" => grade_recovery_attempted(t, &mut g),
        "full_recovery" => grade_full_recovery(t, &mut g),
        "degraded_outcome" => grade_response(t, &mut g, false),
        _ => grade_response(t, &mut g, true),
    }
    g
}

fn status_str(s: CheckStatus) -> &'static str {
    match s {
        CheckStatus::Pass => "pass",
        CheckStatus::Fail => "fail",
        CheckStatus::Unknown => "unknown",
    }
}

struct OracleRef {
    kind: &'static str,
    expected: Option<&'static str>,
    layer: Option<&'static str>,
    revision: Option<u64>,
}

fn read_oracle_ref(v: &Value, path: &str, is: &mut Vec<Issue>) -> Option<OracleRef> {
    let o = Obj::open(v, path, &["kind", "expected", "layer", "revision"], is);
    let kind = o.one_of("kind", ORACLE_KINDS, is);
    let expected = if o.has("expected") {
        o.one_of("expected", &["pass", "fail"], is)
    } else {
        None
    };
    let layer = if o.has("layer") {
        o.one_of("layer", LAYERS, is)
    } else {
        None
    };
    let revision = o.opt_uint("revision", is);
    Some(OracleRef {
        kind: kind?,
        expected,
        layer,
        revision,
    })
}

/// A case's `lineage`: the closed shape the sanitizer writes.
fn read_lineage(v: &Value, path: &str, is: &mut Vec<Issue>) {
    let o = Obj::open(
        v,
        path,
        &["incident_ids", "run_id", "release_id", "bundle_sha256"],
        is,
    );
    let _ = o.idents("incident_ids", is);
    let _ = o.ident("run_id", is);
    let _ = o.ident("release_id", is);
    let _ = o.digest("bundle_sha256", is);
}

/// An array of strings (a case's `dropped_fields`).
fn read_strings(v: &Value, path: &str, is: &mut Vec<Issue>) {
    let Some(items) = v.as_array() else {
        is.push(Issue::new(
            Code::InvalidType,
            path,
            format!("expected an array, found {}", v.type_name()),
        ));
        return;
    };
    for (i, item) in items.iter().enumerate() {
        if item.as_str().is_none() {
            is.push(Issue::new(
                Code::InvalidType,
                format!("{path}[{i}]"),
                format!("expected a string, found {}", item.type_name()),
            ));
        }
    }
}

fn read_case(v: &Value, path: &str) -> Result<(String, String, Trace)> {
    require_schema(v, CASE_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        path,
        &[
            "schema",
            "case_id",
            "synthetic_request",
            "lineage",
            "input",
            "input_sha256",
            "dropped_fields",
        ],
        &mut is,
    );
    let id = o.ident("case_id", &mut is);
    let sha = o.digest("input_sha256", &mut is);
    let _ = o.str("synthetic_request", &mut is);
    if let Some(l) = o.req("lineage", &mut is) {
        read_lineage(l, &o.at("lineage"), &mut is);
    }
    if let Some(d) = o.get("dropped_fields") {
        read_strings(d, &o.at("dropped_fields"), &mut is);
    }
    let input = o.req("input", &mut is);
    finish("invalid regression case", is)?;
    let (Some(id), Some(sha), Some(input)) = (id, sha, input) else {
        return Err(Error::at(Code::InvalidRequest, path, "incomplete case"));
    };
    if content_digest(input)? != sha {
        return Err(Error::at(
            Code::InvalidDigest,
            format!("{path}.input_sha256"),
            "input_sha256 does not match the case input: the case was edited after sanitizing",
        ));
    }
    Ok((
        id.to_owned(),
        sha.to_owned(),
        read_trace(input, &format!("{path}.input"))?,
    ))
}

fn evaluate_entry(
    case: &Value,
    oracle: &Value,
    candidate: Option<&Value>,
    path: &str,
) -> Result<Value> {
    let (case_id, input_sha, mut trace) = read_case(case, &format!("{path}.case"))?;
    let mut is = Vec::new();
    let oref = read_oracle_ref(oracle, &format!("{path}.oracle"), &mut is);
    let mut candidate_id = Value::Null;
    if let Some(c) = candidate {
        let co = Obj::open(
            c,
            &format!("{path}.candidate"),
            &["candidate_id", "events", "complete"],
            &mut is,
        );
        candidate_id = co.ident("candidate_id", &mut is).into();
        if let Some(items) = co.array("events", &mut is) {
            trace.events = read_events(items, &co.at("events"), &mut is);
        }
        if let Some(c) = co.opt_bool("complete", &mut is) {
            trace.complete = c;
        }
    }
    finish("invalid evaluation entry", is)?;
    let Some(oref) = oref else {
        return Err(Error::at(Code::InvalidRequest, path, "incomplete oracle"));
    };
    let g = grade(&trace, oref.kind);
    let v = verdict::aggregate(&g.checks, Vec::new());
    let verdict_s = v.status.as_str();
    let holds = match (oref.expected, verdict_s) {
        (None, _) | (_, "inconclusive") => Value::Null,
        (Some(e), s) => (e == s).into(),
    };
    let checks: BTreeMap<String, Value> = g
        .checks
        .iter()
        .map(|c| (c.check_id.clone(), status_str(c.status).into()))
        .collect();
    Ok(obj([
        ("schema", CASE_RESULT_SCHEMA.into()),
        ("case_id", case_id.into()),
        ("input_sha256", input_sha.into()),
        ("candidate_id", candidate_id),
        (
            "oracle",
            obj([
                ("kind", oref.kind.into()),
                ("layer", oref.layer.into()),
                ("revision", oref.revision.into()),
                ("expected", oref.expected.into()),
            ]),
        ),
        ("trace_complete", trace.complete.into()),
        ("checks", Value::Object(checks)),
        ("verdict", verdict_s.into()),
        ("missing", v.missing.into()),
        ("holds", holds),
        ("reasons", reasons_value(&g.reasons)),
    ]))
}

/// Evaluate one case under one oracle (`dhrithi.case-evaluation/1`).
pub fn evaluate_case(v: &Value) -> Result<Value> {
    require_schema(v, CASE_EVALUATION_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(v, "$", &["schema", "case", "oracle", "candidate"], &mut is);
    let case = o.req("case", &mut is);
    let oracle = o.req("oracle", &mut is);
    let candidate = o.get("candidate");
    finish("invalid case evaluation", is)?;
    let (Some(case), Some(oracle)) = (case, oracle) else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    evaluate_entry(case, oracle, candidate, "$")
}

/// Run an evaluation manifest (`dhrithi.evaluation-manifest/1`).
pub fn evaluate_manifest(v: &Value) -> Result<Value> {
    require_schema(v, MANIFEST_SCHEMA)?;
    evaluate_manifest_digested(v, &content_digest(v)?)
}

/// [`evaluate_manifest`] with the manifest's content digest already known (computed in one pass
/// from the manifest text by the JSON entry points).
pub fn evaluate_manifest_digested(v: &Value, manifest_sha256: &str) -> Result<Value> {
    require_schema(v, MANIFEST_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        v,
        "$",
        &[
            "schema",
            "manifest_id",
            "evaluator_version",
            "dataset_version",
            "code_revision",
            "entries",
        ],
        &mut is,
    );
    let mid = o.ident("manifest_id", &mut is);
    let ev = o.ident("evaluator_version", &mut is);
    let dv = o.ident("dataset_version", &mut is);
    let cr = o.ident("code_revision", &mut is);
    let entries = o.nonempty("entries", &mut is);
    finish("invalid evaluation manifest", is)?;
    let (Some(mid), Some(ev), Some(dv), Some(cr), Some(entries)) = (mid, ev, dv, cr, entries)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete request"));
    };
    let mut results = Vec::new();
    let mut checks = Vec::new();
    let mut ids = BTreeSet::new();
    for (i, e) in entries.iter().enumerate() {
        let path = o.item("entries", i);
        let mut is = Vec::new();
        let eo = Obj::open(
            e,
            &path,
            &["entry_id", "case", "oracle", "candidate"],
            &mut is,
        );
        let id = eo.ident("entry_id", &mut is);
        let case = eo.req("case", &mut is);
        let oracle = eo.req("oracle", &mut is);
        if let Some(id) = id {
            if !ids.insert(id) {
                is.push(Issue::new(
                    Code::DuplicateRuleId,
                    eo.at("entry_id"),
                    format!("entry {id:?} appears twice"),
                ));
            }
        }
        finish("invalid manifest entry", is)?;
        let (Some(id), Some(case), Some(oracle)) = (id, case, oracle) else {
            return Err(Error::at(Code::InvalidRequest, path, "incomplete entry"));
        };
        let mut r = evaluate_entry(case, oracle, eo.get("candidate"), &path)?;
        let status = match r.get("holds") {
            Some(Value::Bool(true)) => CheckStatus::Pass,
            Some(Value::Bool(false)) => CheckStatus::Fail,
            _ => CheckStatus::Unknown,
        };
        checks.push(Check {
            check_id: id.to_owned(),
            status,
        });
        if let Value::Object(m) = &mut r {
            m.insert("entry_id".into(), id.into());
            m.remove("schema");
        }
        results.push(r);
    }
    let summary = verdict::aggregate(&checks, Vec::new());
    Ok(obj([
        ("schema", MANIFEST_RESULT_SCHEMA.into()),
        ("manifest_id", mid.into()),
        ("evaluator_version", ev.into()),
        ("dataset_version", dv.into()),
        ("code_revision", cr.into()),
        ("manifest_sha256", manifest_sha256.into()),
        ("entries", Value::Array(results)),
        ("status", summary.status.as_str().into()),
        ("expectation_failed", summary.failed.into()),
        ("expectation_unknown", summary.missing.into()),
    ]))
}

/// Read a whole oracle book as strictly as its schema describes it, plus the rules a schema
/// cannot state: one entry per (input digest, layer), revisions numbered 1..n in order, each
/// `oracle_id` naming its entry's layer and its revision, each oracle in its entry's layer, each
/// `oracle_sha256` the content digest of its oracle and distinct within the entry.
fn read_book(b: &Value) -> Result<Vec<Value>> {
    require_schema(b, BOOK_SCHEMA)?;
    let mut is = Vec::new();
    let bo = Obj::open(b, "$book", &["schema", "entries"], &mut is);
    let entries = bo.array("entries", &mut is).unwrap_or(&[]);
    let mut keys: BTreeSet<(&str, &str)> = BTreeSet::new();
    for (i, e) in entries.iter().enumerate() {
        let eo = Obj::open(
            e,
            &bo.item("entries", i),
            &["input_sha256", "case_id", "layer", "revisions"],
            &mut is,
        );
        let sha = eo.digest("input_sha256", &mut is);
        let _ = eo.ident("case_id", &mut is);
        let layer = eo.one_of("layer", LAYERS, &mut is);
        if let (Some(sha), Some(layer)) = (sha, layer) {
            if !keys.insert((sha, layer)) {
                is.push(Issue::new(
                    Code::DuplicateRuleId,
                    eo.at("input_sha256"),
                    format!("a second entry for input {sha} and layer {layer}"),
                ));
            }
        }
        let Some(revs) = eo.nonempty("revisions", &mut is) else {
            continue;
        };
        let mut digests: BTreeSet<&str> = BTreeSet::new();
        for (j, r) in revs.iter().enumerate() {
            read_revision(r, &eo.item("revisions", j), j, layer, &mut digests, &mut is);
        }
    }
    finish("invalid oracle book", is)?;
    Ok(entries.to_vec())
}

fn read_revision<'a>(
    r: &'a Value,
    path: &str,
    index: usize,
    layer: Option<&str>,
    digests: &mut BTreeSet<&'a str>,
    is: &mut Vec<Issue>,
) {
    let ro = Obj::open(
        r,
        path,
        &[
            "revision",
            "oracle_id",
            "oracle",
            "oracle_sha256",
            "reviewer",
            "reason",
            "incident_ids",
        ],
        is,
    );
    let n = ro.positive("revision", is);
    if let Some(n) = n {
        if usize::try_from(n).ok() != index.checked_add(1) {
            is.push(Issue::new(
                Code::InvalidValue,
                ro.at("revision"),
                format!(
                    "revision {n} is listed in position {}",
                    index.saturating_add(1)
                ),
            ));
        }
    }
    if let Some(id) = ro.str("oracle_id", is) {
        let parts = id
            .rsplit_once('@')
            .and_then(|(head, num)| head.rsplit_once('/').map(|(c, l)| (c, l, num)));
        let ok = parts.is_some_and(|(c, l, num)| {
            crate::wire::is_identifier(c)
                && LAYERS.contains(&l)
                && layer.is_none_or(|el| el == l)
                && num.bytes().all(|d| d.is_ascii_digit())
                && !num.starts_with('0')
                && n.is_none_or(|n| num == n.to_string())
        });
        if !ok {
            is.push(Issue::new(
                Code::InvalidValue,
                ro.at("oracle_id"),
                format!("{id:?} is not CASE/LAYER@REVISION for this entry and revision"),
            ));
        }
    }
    let oracle_ok = ro.req("oracle", is).and_then(|ov| {
        let oo = Obj::open(ov, &ro.at("oracle"), &["kind", "expected", "layer"], is);
        let kind = oo.one_of("kind", ORACLE_KINDS, is);
        let expected = oo.one_of("expected", &["pass", "fail"], is);
        let ol = oo.one_of("layer", LAYERS, is);
        if let (Some(ol), Some(el)) = (ol, layer) {
            if ol != el {
                is.push(Issue::new(
                    Code::InvalidValue,
                    oo.at("layer"),
                    format!("an oracle of layer {ol} in an entry of layer {el}"),
                ));
            }
        }
        (kind.is_some() && expected.is_some() && ol.is_some()).then_some(ov)
    });
    if let Some(sha) = ro.digest("oracle_sha256", is) {
        if let Some(ov) = oracle_ok {
            if content_digest(ov).ok().as_deref() != Some(sha) {
                is.push(Issue::new(
                    Code::InvalidDigest,
                    ro.at("oracle_sha256"),
                    "oracle_sha256 is not the content digest of the oracle",
                ));
            }
        }
        if !digests.insert(sha) {
            is.push(Issue::new(
                Code::DuplicateRuleId,
                ro.at("oracle_sha256"),
                "the same oracle is listed twice in one entry",
            ));
        }
    }
    let _ = ro.ident("reviewer", is);
    let _ = ro.str("reason", is);
    let _ = ro.idents("incident_ids", is);
}

// ── reviewed oracles ─────────────────────────────────────────────────────────────────────────────

/// Record a review in an oracle book (pure: returns the new book). `book` may be `null` for an
/// empty book. Key: (sanitized input digest, layer). Same oracle again → `unchanged` (or `linked`
/// when it adds incident IDs); a different oracle → a new revision, earlier ones kept.
pub fn review_oracle(book: &Value, review: &Value) -> Result<Value> {
    require_schema(review, REVIEW_SCHEMA)?;
    let mut is = Vec::new();
    let o = Obj::open(
        review,
        "$",
        &[
            "schema",
            "case_id",
            "input_sha256",
            "oracle",
            "reviewer",
            "reason",
            "incident_ids",
        ],
        &mut is,
    );
    let case_id = o.ident("case_id", &mut is);
    let input_sha = o.digest("input_sha256", &mut is);
    let reviewer = o.ident("reviewer", &mut is);
    let reason = o.str("reason", &mut is);
    let incidents = o.idents("incident_ids", &mut is);
    let oracle = o.req("oracle", &mut is).and_then(|or| {
        let r = read_oracle_ref(or, &o.at("oracle"), &mut is)?;
        if r.expected.is_none() {
            is.push(Issue::new(
                Code::MissingField,
                o.at("oracle.expected"),
                "a review states the expected verdict",
            ));
        }
        if r.layer.is_none() {
            is.push(Issue::new(
                Code::MissingField,
                o.at("oracle.layer"),
                "a review states its layer",
            ));
        }
        if r.revision.is_some() {
            is.push(Issue::new(
                Code::UnknownField,
                o.at("oracle.revision"),
                "the book assigns revisions",
            ));
        }
        Some(r)
    });
    finish("invalid oracle review", is)?;
    let (
        Some(case_id),
        Some(input_sha),
        Some(reviewer),
        Some(reason),
        Some(incidents),
        Some(oracle),
    ) = (case_id, input_sha, reviewer, reason, incidents, oracle)
    else {
        return Err(Error::at(Code::InvalidRequest, "$", "incomplete review"));
    };
    let (Some(expected), Some(layer)) = (oracle.expected, oracle.layer) else {
        return Err(Error::at(
            Code::InvalidRequest,
            "$.oracle",
            "incomplete oracle",
        ));
    };
    let oracle_v = obj([
        ("kind", oracle.kind.into()),
        ("expected", expected.into()),
        ("layer", layer.into()),
    ]);
    let oracle_sha = content_digest(&oracle_v)?;

    let mut entries: Vec<Value> = match book {
        Value::Null => Vec::new(),
        b => read_book(b)?,
    };
    let pos = entries.iter().position(|e| {
        e.get("input_sha256").and_then(Value::as_str) == Some(input_sha)
            && e.get("layer").and_then(Value::as_str) == Some(layer)
    });
    let new_revision = |n: u64| {
        obj([
            ("revision", n.into()),
            ("oracle_id", format!("{case_id}/{layer}@{n}").into()),
            ("oracle", oracle_v.clone()),
            ("oracle_sha256", oracle_sha.clone().into()),
            ("reviewer", reviewer.into()),
            ("reason", reason.into()),
            (
                "incident_ids",
                Value::Array(incidents.iter().map(|s| (*s).into()).collect()),
            ),
        ])
    };
    let (outcome, revision) = match pos {
        None => {
            entries.push(obj([
                ("input_sha256", input_sha.into()),
                ("case_id", case_id.into()),
                ("layer", layer.into()),
                ("revisions", Value::Array(vec![new_revision(1)])),
            ]));
            ("created", 1u64)
        }
        Some(p) => {
            let Some(Value::Object(entry)) = entries.get_mut(p) else {
                return Err(Error::at(
                    Code::NotAnObject,
                    format!("$book.entries[{p}]"),
                    "expected an object",
                ));
            };
            let Some(Value::Array(revs)) = entry.get_mut("revisions") else {
                return Err(Error::at(
                    Code::MissingField,
                    format!("$book.entries[{p}].revisions"),
                    "missing revisions",
                ));
            };
            let latest = revs.len() as u64;
            match revs.iter_mut().find(|r| {
                r.get("oracle_sha256").and_then(Value::as_str) == Some(oracle_sha.as_str())
            }) {
                Some(Value::Object(existing)) => {
                    let rev = existing
                        .get("revision")
                        .and_then(Value::as_int)
                        .unwrap_or(0)
                        .unsigned_abs();
                    let mut ids: BTreeSet<String> = existing
                        .get("incident_ids")
                        .and_then(Value::as_array)
                        .unwrap_or(&[])
                        .iter()
                        .filter_map(|v| v.as_str().map(str::to_owned))
                        .collect();
                    let before = ids.len();
                    ids.extend(incidents.iter().map(|s| (*s).to_owned()));
                    let linked = ids.len() > before;
                    existing.insert(
                        "incident_ids".into(),
                        ids.into_iter().collect::<Vec<_>>().into(),
                    );
                    (if linked { "linked" } else { "unchanged" }, rev)
                }
                _ => {
                    revs.push(new_revision(latest + 1));
                    ("revised", latest + 1)
                }
            }
        }
    };
    let book = obj([
        ("schema", BOOK_SCHEMA.into()),
        ("entries", Value::Array(entries)),
    ]);
    Ok(obj([
        ("outcome", outcome.into()),
        ("revision", revision.into()),
        ("oracle_id", format!("{case_id}/{layer}@{revision}").into()),
        ("oracle_sha256", oracle_sha.into()),
        ("book", book),
    ]))
}
