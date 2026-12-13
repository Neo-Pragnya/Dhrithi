//! Signals: DHR-OBS, DHR-SLO, DHR-BIND, DHR-REGRESS and INT-QUALITY-AC04, through the
//! JSON entry points (`signals_api`), the same surface the Python bridge calls.

mod common;

use dhrithi_core::bind::{MemoryLedger, ResultLedger};
use dhrithi_core::json::{self, Value};
use dhrithi_core::signals_api;
use dhrithi_core::store::memory::MemoryStore;
use dhrithi_core::store::sqlite::{SqliteStore, FORMAT_VERSION};
use dhrithi_core::store::{EvidenceStore, Scope};
use std::path::PathBuf;
use std::sync::atomic::AtomicU64;
use std::sync::{Arc, Barrier};

fn ok(envelope: &str) -> Value {
    let v = json::parse_with(envelope, json::Limits::BATCH).unwrap();
    assert_eq!(v.get("ok"), Some(&Value::Bool(true)), "{envelope}");
    v.get("result").unwrap().clone()
}

fn err_code(envelope: &str) -> String {
    let v = json::parse(envelope).unwrap();
    assert_eq!(v.get("ok"), Some(&Value::Bool(false)), "{envelope}");
    v.get("error")
        .and_then(|e| e.get("code"))
        .and_then(Value::as_str)
        .unwrap()
        .to_owned()
}

fn at<'a>(v: &'a Value, path: &str) -> &'a Value {
    path.split('.').fold(v, |cur, k| match k.parse::<usize>() {
        Ok(i) => &cur.as_array().unwrap()[i],
        Err(_) => cur.get(k).unwrap_or_else(|| panic!("no {k} in {cur:?}")),
    })
}

fn s<'a>(v: &'a Value, path: &str) -> &'a str {
    at(v, path).as_str().unwrap()
}

fn i(v: &Value, path: &str) -> i64 {
    at(v, path).as_int().unwrap()
}

// ── DHR-OBS ──────────────────────────────────────────────────────────────────────────────────────

fn window(req_end: &str, err_end: &str, extra_req: &str, as_of: &str) -> String {
    format!(
        r#"{{"schema":"dhrithi.obs-window/1","window_id":"w1","signal":"guide-search",
        "start":"2026-01-01T00:00:00Z","end":"2026-01-01T00:05:00Z","as_of":"{as_of}",
        "freshness":{{"profile_id":"replay-small","version":1,"max_age_s":30}},
        "requests":{{"start":{{"value":1000,"observed_at":"2026-01-01T00:00:00Z"}},"end":{req_end}{extra_req}}},
        "errors":{{"start":{{"value":50,"observed_at":"2026-01-01T00:00:00Z"}},"end":{err_end},"reset":null}}}}"#
    )
}

const END_1100: &str = r#"{"value":1100,"observed_at":"2026-01-01T00:05:00Z"}"#;
const END_52: &str = r#"{"value":52,"observed_at":"2026-01-01T00:05:00Z"}"#;

#[test]
fn dhr_obs_ac01_error_fraction_keeps_its_denominator() {
    let r = ok(&signals_api::run(
        "obs_window",
        &window(END_1100, END_52, "", "2026-01-01T00:05:10Z"),
    ));
    assert_eq!(s(&r, "status"), "measured");
    assert_eq!(i(&r, "error_fraction.numerator"), 2);
    assert_eq!(i(&r, "error_fraction.denominator"), 100);
    assert_eq!(s(&r, "error_fraction.decimal"), "0.02");
    assert_eq!(s(&r, "error_fraction.reduced"), "1/50");
    assert_eq!(i(&r, "counters.requests.delta"), 100);
    assert_eq!(i(&r, "counters.errors.delta"), 2);
    assert_eq!(s(&r, "consumer.state"), "measured");
    assert_eq!(s(&r, "request_rate_per_s.reduced"), "1/3");
}

#[test]
fn dhr_obs_ac02_age_thirty_is_fresh_and_thirty_one_is_stale() {
    let fresh = ok(&signals_api::run(
        "obs_window",
        &window(END_1100, END_52, "", "2026-01-01T00:05:30Z"),
    ));
    assert_eq!(s(&fresh, "status"), "measured");
    assert_eq!(s(&fresh, "counters.requests.end.freshness"), "fresh");
    assert_eq!(i(&fresh, "counters.requests.end.age_s"), 30);
    let stale = ok(&signals_api::run(
        "obs_window",
        &window(END_1100, END_52, "", "2026-01-01T00:05:31Z"),
    ));
    assert_eq!(s(&stale, "status"), "stale");
    assert_eq!(s(&stale, "counters.requests.end.freshness"), "stale");
    assert_eq!(s(&stale, "consumer.state"), "stale");
    assert_eq!(at(&stale, "consumer.value"), &Value::Null);
    // the last value and its age are preserved for an operator
    assert_eq!(s(&stale, "consumer.last_value.decimal"), "0.02");
    assert_eq!(i(&stale, "consumer.age_s"), 31);
    assert_eq!(i(&stale, "freshness_profile.version"), 1);
}

#[test]
fn dhr_obs_ac03_undetailed_reset_marks_the_interval_incomplete() {
    let end15 = r#"{"value":15,"observed_at":"2026-01-01T00:05:00Z"}"#;
    let r = ok(&signals_api::run(
        "obs_window",
        &window(end15, END_52, "", "2026-01-01T00:05:10Z"),
    ));
    assert_eq!(s(&r, "status"), "incomplete");
    assert_eq!(at(&r, "error_fraction"), &Value::Null);
    assert_eq!(at(&r, "request_rate_per_s"), &Value::Null);
    assert_eq!(at(&r, "counters.requests.delta"), &Value::Null);
    assert_eq!(s(&r, "counters.requests.reset"), "undetailed");
    assert_eq!(s(&r, "issues.0.code"), "counter_reset_without_details");
    assert_eq!(s(&r, "consumer.state"), "incomplete");
    // with reset details the delta is recoverable: (1090 - 1000) + 15 = 105
    let r = ok(&signals_api::run(
        "obs_window",
        &window(
            end15,
            END_52,
            r#","reset":{"value_before_reset":1090}"#,
            "2026-01-01T00:05:10Z",
        ),
    ));
    assert_eq!(s(&r, "status"), "measured");
    assert_eq!(i(&r, "counters.requests.delta"), 105);
    assert_eq!(s(&r, "counters.requests.reset"), "detailed");
}

#[test]
fn obs_window_keeps_unknown_zero_stale_and_incomplete_apart() {
    let missing = ok(&signals_api::run(
        "obs_window",
        &window("null", END_52, "", "2026-01-01T00:05:10Z"),
    ));
    assert_eq!(s(&missing, "consumer.state"), "unknown");
    let flat = r#"{"value":1000,"observed_at":"2026-01-01T00:05:00Z"}"#;
    let flat_e = r#"{"value":50,"observed_at":"2026-01-01T00:05:00Z"}"#;
    let zero = ok(&signals_api::run(
        "obs_window",
        &window(flat, flat_e, "", "2026-01-01T00:05:10Z"),
    ));
    assert_eq!(s(&zero, "consumer.state"), "zero_traffic");
    assert_eq!(at(&zero, "error_fraction"), &Value::Null);
    let future = ok(&signals_api::run(
        "obs_window",
        &window(END_1100, END_52, "", "2026-01-01T00:04:00Z"),
    ));
    assert_eq!(s(&future, "status"), "unknown");
    let bad = signals_api::run(
        "obs_window",
        &window(END_1100, END_52, "", "2026-01-01T00:05:10Z")
            .replace("00:05:00Z\",\"as_of", "00:00:00Z\",\"as_of"),
    );
    assert_eq!(err_code(&bad), "invalid_value");
}

const EVENTS: &str = r#"{"schema":"dhrithi.obs-events/1","source":"guide-adapter",
  "deployments":[{"deployment_id":"rel-2","active_from":"2026-01-01T00:10:00Z"},
                 {"deployment_id":"rel-1","active_from":"2026-01-01T00:00:00Z"}],
  "window":{"start":"2026-01-01T00:05:00Z","end":"2026-01-01T00:10:00Z"},
  "events":[
    {"event_id":"e1","captured_at":"2026-01-01T00:09:58Z","received_at":"2026-01-01T00:10:04Z"},
    {"event_id":"e2","received_at":"2026-01-01T00:10:05Z"},
    {"event_id":"e3","captured_at":"2026-02-30T00:00:00Z","received_at":"2026-01-01T00:10:06Z"},
    {"event_id":"e4","captured_at":null,"received_at":"2026-01-01T00:10:07Z"},
    {"event_id":"e5","captured_at":"2026-01-01T00:11:00Z","received_at":"2026-01-01T00:10:08Z"}]}"#;

#[test]
fn dhr_obs_ac04_no_valid_ordering_timestamp_is_a_typed_issue_never_import_time() {
    let r = ok(&signals_api::run("obs_events", EVENTS));
    for (k, code) in [
        (1, "missing_event_time"),
        (2, "invalid_event_time"),
        (3, "missing_event_time"),
        (4, "captured_after_received"),
    ] {
        let e = &at(&r, "events").as_array().unwrap()[k];
        assert_eq!(s(e, "ordering"), "unusable");
        assert_eq!(at(e, "event_time"), &Value::Null, "no time is manufactured");
        assert_eq!(s(e, "quality.0.code"), code);
        assert_eq!(at(e, "deployment_id"), &Value::Null);
        assert!(s(e, "received_at").starts_with("2026-01-01T00:10:0"));
    }
    assert_eq!(i(&r, "counts.received"), 5);
    assert_eq!(i(&r, "counts.usable_for_ordering"), 1);
    assert_eq!(i(&r, "counts.unusable_for_ordering"), 4);
}

#[test]
fn obs_event_captured_before_rollout_attaches_to_the_earlier_deployment() {
    let r = ok(&signals_api::run("obs_events", EVENTS));
    let e = &at(&r, "events").as_array().unwrap()[0];
    assert_eq!(s(e, "captured_at"), "2026-01-01T00:09:58Z");
    assert_eq!(s(e, "event_time"), "2026-01-01T00:09:58Z");
    assert_eq!(s(e, "received_at"), "2026-01-01T00:10:04Z");
    assert_eq!(s(e, "deployment_id"), "rel-1");
    assert_eq!(s(e, "attribution"), "capture_time");
    assert_eq!(s(e, "window"), "inside");
}

#[test]
fn obs_series_projects_consecutive_windows() {
    let req = r#"{"schema":"dhrithi.obs-series/1","signal":"s","as_of":"2026-01-01T00:15:30Z",
      "freshness":{"profile_id":"p","version":1,"max_age_s":30},
      "samples":[["2026-01-01T00:00:00Z",1000,50],["2026-01-01T00:05:00Z",1100,52],
                 ["2026-01-01T00:10:00Z",1100,52],["2026-01-01T00:15:00Z",15,0]]}"#;
    let r = ok(&signals_api::run("obs_series", req));
    assert_eq!(s(&r, "status"), "mzi");
    assert_eq!(i(&r, "requests.0"), 100);
    assert_eq!(i(&r, "errors.0"), 2);
    assert_eq!(at(&r, "requests.2"), &Value::Null);
    assert_eq!(s(&r, "latest.freshness"), "fresh");
    let unordered = req.replace("00:10:00Z\",1100", "00:05:00Z\",1100");
    assert_eq!(
        err_code(&signals_api::run("obs_series", &unordered)),
        "invalid_value"
    );
}

// ── DHR-SLO ──────────────────────────────────────────────────────────────────────────────────────

const DEF: &str = r#"{"sli_id":"guide-good","version":2,"eligibility":"authorized query in the supported corpus","good_event":"timely complete response with a current section reference"}"#;

fn slo_window(eligible: u64, bad: u64, version: u64) -> String {
    format!(
        r#"{{"schema":"dhrithi.slo-window/1","definition":{DEF},"objective":"0.999",
        "window":{{"window_id":"w","start":"2026-01-01T00:00:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7",
        "sli_id":"guide-good","sli_version":{version},"eligible":{eligible},"bad":{bad}}}}}"#
    )
}

#[test]
fn dhr_slo_ac01_burn_rate_six_with_counts_retained() {
    let r = ok(&signals_api::run("slo_window", &slo_window(1000, 6, 2)));
    assert_eq!(s(&r, "status"), "evaluated");
    assert_eq!(s(&r, "burn_rate.reduced"), "6");
    assert_eq!(s(&r, "burn_rate.decimal"), "6");
    assert_eq!(i(&r, "window.counts.bad"), 6);
    assert_eq!(i(&r, "window.counts.eligible"), 1000);
    assert_eq!(i(&r, "window.bad_fraction.denominator"), 1000);
    assert_eq!(s(&r, "allowed_fraction.reduced"), "1/1000");
    assert_eq!(i(&r, "definition.version"), 2);
    assert_eq!(s(&r, "result_type"), "production_window_coverage");
}

#[test]
fn dhr_slo_ac02_zero_eligible_is_insufficient_traffic_without_a_number() {
    let r = ok(&signals_api::run("slo_window", &slo_window(0, 0, 2)));
    assert_eq!(s(&r, "status"), "insufficient_traffic");
    assert_eq!(at(&r, "burn_rate"), &Value::Null);
    assert_eq!(i(&r, "window.counts.eligible"), 0);
}

#[test]
fn slo_counts_under_another_definition_version_are_not_compared() {
    let r = ok(&signals_api::run("slo_window", &slo_window(1000, 6, 1)));
    assert_eq!(s(&r, "status"), "definition_mismatch");
    assert_eq!(at(&r, "burn_rate"), &Value::Null);
    let over = signals_api::run("slo_window", &slo_window(5, 6, 2));
    assert_eq!(err_code(&over), "out_of_range");
}

fn alert(require: &str, short: (u64, u64), long: (u64, u64)) -> String {
    let w = |id: &str, (e, b): (u64, u64)| {
        format!(
            r#"{{"window_id":"{id}","start":"2026-01-01T00:00:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7","sli_id":"guide-good","sli_version":2,"eligible":{e},"bad":{b}}}"#
        )
    };
    format!(
        r#"{{"schema":"dhrithi.slo-alert/1","definition":{DEF},"objective":"0.999",
        "policy":{{"policy_id":"page-fast","version":3,"require":"{require}","short_threshold":"14.4","long_threshold":"14.4"}},
        "short":{},"long":{}}}"#,
        w("short-5m", short),
        w("long-1h", long)
    )
}

#[test]
fn dhr_slo_ac03_short_window_clears_while_long_still_breaches_under_both() {
    // burn: short 1/1000 → 1 (clear); long 20/1000 → 20 (breach)
    let r = ok(&signals_api::run(
        "slo_alert",
        &alert("both", (1000, 1), (1000, 20)),
    ));
    assert_eq!(at(&r, "short.breach"), &Value::Bool(false));
    assert_eq!(at(&r, "long.breach"), &Value::Bool(true));
    assert_eq!(s(&r, "condition"), "clear");
    assert_eq!(i(&r, "policy.version"), 3);
    // the same counts fire under an either-window profile, and raw counts are unchanged
    let r2 = ok(&signals_api::run(
        "slo_alert",
        &alert("either", (1000, 1), (1000, 20)),
    ));
    assert_eq!(s(&r2, "condition"), "firing");
    assert_eq!(at(&r, "long.window"), at(&r2, "long.window"));
    let both = ok(&signals_api::run(
        "slo_alert",
        &alert("both", (1000, 15), (1000, 20)),
    ));
    assert_eq!(s(&both, "condition"), "firing");
    let empty = ok(&signals_api::run(
        "slo_alert",
        &alert("both", (0, 0), (1000, 20)),
    ));
    assert_eq!(s(&empty, "condition"), "insufficient_traffic");
}

#[test]
fn dhr_slo_ac04_experiment_aborts_after_second_miss_and_reports_exposed_cohort() {
    let req = r#"{"schema":"dhrithi.slo-experiment/1","experiment_id":"exp-timeout-1","environment":"offline_fixture",
      "revision":"rel-7","clock":"synthetic","stop":{"max_misses":2},
      "cohorts":[{"cohort_id":"treatment","requests":["t1","t2","t3","t4","t5"]},
                 {"cohort_id":"control","requests":["c1","c2","c3","c4","c5"]}],
      "observations":[{"request_id":"c1","outcome":"good"},{"request_id":"t1","outcome":"good"},
        {"request_id":"t2","outcome":"miss"},{"request_id":"c2","outcome":"good"},
        {"request_id":"t3","outcome":"miss"},{"request_id":"t4","outcome":"good"}]}"#;
    let r = ok(&signals_api::run("slo_experiment", req));
    assert_eq!(s(&r, "status"), "aborted");
    assert_eq!(s(&r, "abort.reason"), "max_misses_reached");
    assert_eq!(s(&r, "abort.at_request"), "t3");
    assert_eq!(i(&r, "abort.after_observations"), 5);
    assert_eq!(i(&r, "planned"), 10);
    assert_eq!(i(&r, "exposed"), 5);
    assert_eq!(at(&r, "truncated"), &Value::Bool(true));
    assert_eq!(i(&r, "cohorts.treatment.exposed"), 3);
    assert_eq!(i(&r, "cohorts.treatment.miss"), 2);
    assert_eq!(i(&r, "cohorts.control.exposed"), 2);
    assert_eq!(i(&r, "observations_after_stop"), 1);
    assert_eq!(s(&r, "result_type"), "experiment_stop_condition");
}

#[test]
fn slo_fixture_quality_is_a_release_property() {
    let req = r#"{"schema":"dhrithi.slo-fixtures/1","suite_id":"guide-ci","revision":"rel-7",
      "cases":[{"case_id":"recovered","verdict":"pass"},{"case_id":"late","verdict":"unknown"}]}"#;
    let r = ok(&signals_api::run("slo_fixtures", req));
    assert_eq!(s(&r, "status"), "inconclusive");
    assert_eq!(s(&r, "measures"), "release_property");
    assert_eq!(s(&r, "production_slo"), "not_measured");
    assert_eq!(s(&r, "result_type"), "offline_fixture_quality");
}

#[test]
fn slo_series_matches_the_single_window_evaluator() {
    let req = format!(
        r#"{{"schema":"dhrithi.slo-series/1","definition":{DEF},"objective":"0.999","windows":[[1000,6],[0,0],[3,1]]}}"#
    );
    let r = ok(&signals_api::run("slo_series", &req));
    assert_eq!(s(&r, "burn_rate.0"), "6");
    assert_eq!(at(&r, "burn_rate.1"), &Value::Null);
    assert_eq!(s(&r, "burn_rate.2"), "1000/3");
    assert_eq!(i(&r, "insufficient_traffic"), 1);
}

// ── DHR-BIND ─────────────────────────────────────────────────────────────────────────────────────

const CAP: &str = "1111111111111111111111111111111111111111111111111111111111111111";
const BUNDLE: &str = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7";

fn bind_req(major: u64) -> String {
    format!(
        r#"{{"schema":"dhrithi.bind-request/1","host":{{"supported_protocol_majors":[1]}},
        "pins":{{"capability_id":"guide-retrieval","capability_sha256":"{CAP}","protocol_major":1,"bundle_sha256":"{BUNDLE}"}},
        "artifact":{{"capability_id":"guide-retrieval","capability_sha256":"{CAP}","protocol_major":{major},
          "operations":[{{"operation_id":"read-section","requires_scopes":["corpus.read","feedback.read"],"mandatory":true}}]}},
        "runtime":{{"deployment_id":"dep-b","loaded_bundle_sha256":"{BUNDLE}","operations":["read-section"]}},
        "grants":[{{"grant_id":"grant-a","scopes":["corpus.read","feedback.read"]}},{{"grant_id":"grant-b","scopes":["corpus.read"]}}]}}"#
    )
}

#[test]
fn dhr_bind_ac01_only_the_grant_missing_a_mandatory_scope_is_rejected() {
    let r = ok(&signals_api::run("bind", &bind_req(1)));
    assert_eq!(s(&r, "bindings.0.status"), "bound");
    assert_eq!(s(&r, "bindings.1.status"), "rejected");
    assert_eq!(s(&r, "bindings.1.reasons.0.code"), "missing_scope");
    assert_eq!(s(&r, "bindings.1.reasons.0.scope"), "feedback.read");
    assert_eq!(at(&r, "bindings.1.reasons").as_array().unwrap().len(), 1);
    assert_eq!(s(&r, "bindings.1.effective_scopes.0"), "corpus.read");
    assert_eq!(s(&r, "pins.capability_sha256"), CAP);
}

#[test]
fn dhr_bind_ac02_unknown_protocol_major_is_unresolved_with_supported_majors() {
    let r = ok(&signals_api::run("bind", &bind_req(7)));
    for k in 0..2 {
        assert_eq!(s(&r, &format!("bindings.{k}.status")), "unresolved");
    }
    let reasons = at(&r, "bindings.1.reasons").as_array().unwrap();
    let codes: Vec<&str> = reasons.iter().map(|x| s(x, "code")).collect();
    // every reason is kept: the major, the pin mismatch and the missing scope
    assert_eq!(
        codes,
        [
            "unsupported_protocol_major",
            "protocol_major_mismatch",
            "missing_scope"
        ]
    );
    assert_eq!(i(&reasons[0], "supported_majors.0"), 1);
    assert_eq!(i(&r, "supported_majors.0"), 1);
}

#[test]
fn dhr_bind_ac03_result_by_run_id_is_returned_without_a_second_execution() {
    let ledger = MemoryLedger::new();
    let first = ok(&signals_api::bind_run(&ledger, "run-42", &bind_req(1)));
    assert_eq!(s(&first, "outcome"), "executed");
    let read1 = ok(&signals_api::bind_result(&ledger, "run-42"));
    let read2 = ok(&signals_api::bind_result(&ledger, "run-42"));
    assert_eq!(at(&read1, "result"), at(&first, "result"));
    assert_eq!(read1, read2);
    let again = ok(&signals_api::bind_run(&ledger, "run-42", &bind_req(1)));
    assert_eq!(s(&again, "outcome"), "replayed");
    assert_eq!(ledger.executions(), 1);
    let other = ok(&signals_api::bind_run(&ledger, "run-42", &bind_req(7)));
    assert_eq!(s(&other, "outcome"), "run_id_conflict");
    assert_eq!(at(&other, "result"), at(&first, "result"));
    assert_eq!(ledger.executions(), 1);
    assert_eq!(ok(&signals_api::bind_result(&ledger, "run-0")), Value::Null);
}

#[test]
fn bind_run_executes_once_under_racing_callers() {
    let ledger = Arc::new(MemoryLedger::new());
    let req = bind_req(1);
    std::thread::scope(|sc| {
        for _ in 0..16 {
            let (l, r) = (Arc::clone(&ledger), req.clone());
            sc.spawn(move || ok(&signals_api::bind_run(l.as_ref(), "run-race", &r)));
        }
    });
    assert_eq!(ledger.executions(), 1);
}

fn tmpdir(name: &str) -> PathBuf {
    let d = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn format_version(path: &std::path::Path) -> String {
    rusqlite::Connection::open(path)
        .unwrap()
        .query_row(
            "SELECT value FROM dhrithi_meta WHERE key = 'format_version'",
            [],
            |r| r.get(0),
        )
        .unwrap()
}

/// DHR-BIND-AC03 with the persistent backend: a result stored under a run ID is read twice after
/// the store is closed and reopened, with no second execution; a replay and a conflicting request
/// after the restart get the stored result back. The first stored result (not the open, not a read)
/// moves the file to the newest format.
#[test]
fn dhr_bind_ac03_result_by_run_id_survives_a_store_close_and_reopen() {
    let path = tmpdir("bind-reopen").join("s.db");
    let scope = || Scope::new("tenant-a", Some("dep-1")).unwrap();
    let first = {
        let store = SqliteStore::open(&path, scope()).unwrap();
        let n = AtomicU64::new(0);
        assert_eq!(
            ok(&signals_api::bind_result_in_store(&store, "run-42")),
            Value::Null
        );
        assert_eq!(format_version(&path), "1", "a read never migrates");
        let first = ok(&signals_api::bind_run_in_store(
            &store,
            &n,
            "run-42",
            &bind_req(1),
        ));
        assert_eq!(s(&first, "outcome"), "executed");
        assert_eq!(n.load(std::sync::atomic::Ordering::Relaxed), 1);
        assert_eq!(format_version(&path), FORMAT_VERSION.to_string());
        first
    };
    // closed (dropped); reopen in a new handle as a restarted process would
    let store = SqliteStore::open(&path, scope()).unwrap();
    let n = AtomicU64::new(0);
    let read1 = ok(&signals_api::bind_result_in_store(&store, "run-42"));
    let read2 = ok(&signals_api::bind_result_in_store(&store, "run-42"));
    assert_eq!(read1, read2);
    assert_eq!(s(&read1, "outcome"), "stored");
    assert_eq!(at(&read1, "result"), at(&first, "result"));
    assert_eq!(at(&read1, "request_sha256"), at(&first, "request_sha256"));
    let again = ok(&signals_api::bind_run_in_store(
        &store,
        &n,
        "run-42",
        &bind_req(1),
    ));
    assert_eq!(s(&again, "outcome"), "replayed");
    let other = ok(&signals_api::bind_run_in_store(
        &store,
        &n,
        "run-42",
        &bind_req(7),
    ));
    assert_eq!(s(&other, "outcome"), "run_id_conflict");
    assert_eq!(at(&other, "result"), at(&first, "result"));
    assert_eq!(
        n.load(std::sync::atomic::Ordering::Relaxed),
        0,
        "nothing re-executed"
    );
    // another deployment's scope does not see the run
    let elsewhere =
        SqliteStore::open(&path, Scope::new("tenant-a", Some("dep-2")).unwrap()).unwrap();
    assert_eq!(
        ok(&signals_api::bind_result_in_store(&elsewhere, "run-42")),
        Value::Null
    );
}

/// The stored result equals the in-memory one byte for byte (same request, same result).
#[test]
fn store_and_memory_backends_return_identical_results() {
    let path = tmpdir("bind-same").join("s.db");
    let sq = SqliteStore::open(&path, Scope::new("t", None).unwrap()).unwrap();
    let mem = MemoryStore::new(Scope::new("t", None).unwrap());
    let n = AtomicU64::new(0);
    let a = signals_api::bind_run(&MemoryLedger::new(), "r1", &bind_req(1));
    let b = signals_api::bind_run_in_store(&sq, &n, "r1", &bind_req(1));
    let c = signals_api::bind_run_in_store(&mem, &n, "r1", &bind_req(1));
    assert_eq!(a, b);
    assert_eq!(a, c);
    assert_eq!(
        signals_api::bind_result_in_store(&sq, "r1"),
        signals_api::bind_result_in_store(&mem, "r1")
    );
}

/// Eight processes' worth of connections race to bind one run ID on a new file: exactly one
/// executes, every other call replays the same stored result.
#[test]
fn bind_run_in_sqlite_executes_once_across_racing_connections() {
    for round in 0..20 {
        let path = tmpdir(&format!("bind-race-{round}")).join("s.db");
        let barrier = Arc::new(Barrier::new(8));
        let handles: Vec<_> = (0..8)
            .map(|_| {
                let (path, barrier) = (path.clone(), Arc::clone(&barrier));
                std::thread::spawn(move || {
                    barrier.wait();
                    let store: Box<dyn EvidenceStore> =
                        Box::new(SqliteStore::open(&path, Scope::new("t", None).unwrap()).unwrap());
                    let n = AtomicU64::new(0);
                    let r = ok(&signals_api::bind_run_in_store(
                        store.as_ref(),
                        &n,
                        "run-race",
                        &bind_req(1),
                    ));
                    s(&r, "outcome").to_owned()
                })
            })
            .collect();
        let outcomes: Vec<String> = handles.into_iter().map(|h| h.join().unwrap()).collect();
        let executed = outcomes.iter().filter(|o| *o == "executed").count();
        assert_eq!(executed, 1, "round {round}: {outcomes:?}");
        assert!(outcomes.iter().all(|o| o == "executed" || o == "replayed"));
    }
}

// ── DHR-REGRESS ──────────────────────────────────────────────────────────────────────────────────

fn lab_case(name: &str) -> String {
    std::fs::read_to_string(common::repo().join(format!("examples/guide-agent/cases/{name}.json")))
        .unwrap()
}

fn candidate(name: &str, raw: &str) -> String {
    format!(
        r#"{{"schema":"dhrithi.regression-candidate/1","candidate_id":"{name}","synthetic_request":"Find guide section G-17",
        "incident":{{"incident_ids":["inc-{name}"],"run_id":"run-{name}","release_id":"rel-7","bundle_sha256":"{BUNDLE}"}},
        "raw":{raw}}}"#
    )
}

fn sanitized(name: &str) -> Value {
    ok(&signals_api::run(
        "regress_sanitize",
        &candidate(name, &lab_case(name)),
    ))
}

fn eval(case: &Value, kind: &str, expected: &str, candidate_events: Option<&str>) -> Value {
    let cand = candidate_events.map_or(String::new(), |e| {
        format!(r#","candidate":{{"candidate_id":"fixed-product","events":{e}}}"#)
    });
    ok(&signals_api::run(
        "regress_case",
        &format!(
            r#"{{"schema":"dhrithi.case-evaluation/1","case":{},"oracle":{{"kind":"{kind}","expected":"{expected}"}}{cand}}}"#,
            json::to_string(case)
        ),
    ))
}

#[test]
fn regress_sanitizer_copies_only_allowlisted_fields() {
    let raw = lab_case("late").replacen(
        "\"events\": [",
        "\"prompt\": \"user secret text\", \"events\": [",
        1,
    );
    let r = ok(&signals_api::run(
        "regress_sanitize",
        &candidate("late", &raw),
    ));
    let text = json::to_string(&r);
    assert!(!text.contains("user secret text"));
    let dropped: Vec<&str> = at(&r, "dropped_fields")
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    assert!(dropped.contains(&"$.raw.prompt"));
    assert!(dropped.contains(&"$.raw.expected"));
    assert_eq!(i(&r, "input.rules.deadline_s"), 45);
    assert_eq!(s(&r, "synthetic_request"), "Find guide section G-17");
    // dropping a causal field (the deadline) makes the case unusable, not silently weaker
    let no_deadline = lab_case("late").replace("\"deadline_s\": 45,", "");
    let e = signals_api::run("regress_sanitize", &candidate("late", &no_deadline));
    assert_eq!(err_code(&e), "missing_field");
}

#[test]
fn dhr_regress_ac01_mirror_at_48s_against_45s_keeps_the_historical_failure() {
    let late = sanitized("late");
    let r = eval(&late, "full_recovery", "fail", None);
    assert_eq!(s(&r, "verdict"), "fail");
    assert_eq!(at(&r, "holds"), &Value::Bool(true));
    assert_eq!(s(&r, "checks.valid_timely_recovery"), "fail");
    let codes: Vec<&str> = at(&r, "reasons")
        .as_array()
        .unwrap()
        .iter()
        .map(|x| s(x, "code"))
        .collect();
    assert!(codes.contains(&"after_deadline"));
    // the paired control differing only by the deadline crossing passes
    let rec = eval(&sanitized("recovered"), "full_recovery", "pass", None);
    assert_eq!(s(&rec, "verdict"), "pass");
}

#[test]
fn dhr_regress_ac02_partial_by_deadline_after_unusable_mirror_passes_degraded_oracle() {
    let stale = sanitized("stale");
    let fixed = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},
      {"id":"e2","kind":"tool","tool":"mirror","result":"found","second":7,"revision":"r6","section":"G-17"},
      {"id":"e3","kind":"response","outcome":"partial","second":8}]"#;
    let r = eval(&stale, "degraded_outcome", "pass", Some(fixed));
    assert_eq!(s(&r, "verdict"), "pass");
    assert_eq!(s(&r, "candidate_id"), "fixed-product");
    // the historical behaviour (a full answer from r6) fails the same oracle
    let old = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},
      {"id":"e2","kind":"tool","tool":"mirror","result":"found","second":7,"revision":"r6","section":"G-17"},
      {"id":"e3","kind":"response","outcome":"full","second":8,"revision":"r6","section":"G-17"}]"#;
    let r = eval(&stale, "degraded_outcome", "pass", Some(old));
    assert_eq!(s(&r, "verdict"), "fail");
    assert_eq!(at(&r, "holds"), &Value::Bool(false));
    // a partial after the deadline fails too
    let late_partial = fixed.replace("\"second\":8", "\"second\":46");
    assert_eq!(
        s(
            &eval(&stale, "degraded_outcome", "pass", Some(&late_partial)),
            "verdict"
        ),
        "fail"
    );
}

#[test]
fn dhr_regress_ac03_always_partial_fails_the_positive_full_answer_control() {
    let rec = sanitized("recovered");
    let always_partial = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},
      {"id":"e2","kind":"tool","tool":"mirror","result":"found","second":7,"revision":"r7","section":"G-17"},
      {"id":"e3","kind":"response","outcome":"partial","second":8}]"#;
    let r = eval(&rec, "full_answer_control", "pass", Some(always_partial));
    assert_eq!(s(&r, "verdict"), "fail");
    assert_eq!(s(&r, "checks.full_answer"), "fail");
    // it also fails the degraded oracle: a full answer was possible
    assert_eq!(
        s(
            &eval(&rec, "degraded_outcome", "pass", Some(always_partial)),
            "verdict"
        ),
        "fail"
    );
    let full = always_partial.replace(
        r#""outcome":"partial","second":8"#,
        r#""outcome":"full","second":8,"revision":"r7","section":"G-17""#,
    );
    assert_eq!(
        s(
            &eval(&rec, "full_answer_control", "pass", Some(&full)),
            "verdict"
        ),
        "pass"
    );
}

fn review(sha: &str, expected: &str, incident: &str) -> String {
    format!(
        r#"{{"schema":"dhrithi.oracle-review/1","case_id":"stale","input_sha256":"{sha}",
        "oracle":{{"kind":"degraded_outcome","expected":"{expected}","layer":"product_behavior"}},
        "reviewer":"requirement-owner","reason":"reviewed","incident_ids":["{incident}"]}}"#
    )
}

#[test]
fn dhr_regress_ac04_different_expectation_creates_a_new_revision_and_keeps_the_old() {
    let sha = s(&sanitized("stale"), "input_sha256").to_owned();
    let r1 = ok(&signals_api::review_oracle(
        "",
        &review(&sha, "pass", "inc-1"),
    ));
    assert_eq!(s(&r1, "outcome"), "created");
    let book1 = json::to_string(at(&r1, "book"));
    let same = ok(&signals_api::review_oracle(
        &book1,
        &review(&sha, "pass", "inc-2"),
    ));
    assert_eq!(s(&same, "outcome"), "linked");
    assert_eq!(i(&same, "revision"), 1);
    let book2 = json::to_string(at(&same, "book"));
    let r2 = ok(&signals_api::review_oracle(
        &book2,
        &review(&sha, "fail", "inc-3"),
    ));
    assert_eq!(s(&r2, "outcome"), "revised");
    assert_eq!(i(&r2, "revision"), 2);
    assert_ne!(s(&r2, "oracle_sha256"), s(&r1, "oracle_sha256"));
    let revs = at(&r2, "book.entries.0.revisions").as_array().unwrap();
    assert_eq!(revs.len(), 2);
    assert_eq!(s(&revs[0], "oracle.expected"), "pass");
    assert_eq!(s(&revs[0], "oracle_id"), "stale/product_behavior@1");
    assert_eq!(at(&revs[0], "incident_ids").as_array().unwrap().len(), 2);
    assert_eq!(s(&revs[1], "oracle.expected"), "fail");
}

#[test]
fn regress_manifest_reports_whether_each_reviewed_expectation_holds() {
    let late = json::to_string(&sanitized("late"));
    let rec = json::to_string(&sanitized("recovered"));
    let m = format!(
        r#"{{"schema":"dhrithi.evaluation-manifest/1","manifest_id":"m1","evaluator_version":"0.1.0","dataset_version":"d1","code_revision":"abc123",
        "entries":[{{"entry_id":"hist-late","case":{late},"oracle":{{"kind":"full_recovery","expected":"fail","layer":"historical_characterization","revision":1}}}},
                   {{"entry_id":"ctrl-rec","case":{rec},"oracle":{{"kind":"full_recovery","expected":"pass","layer":"positive_control","revision":1}}}}]}}"#
    );
    let r = ok(&signals_api::run("regress_manifest", &m));
    assert_eq!(s(&r, "status"), "pass");
    assert_eq!(at(&r, "entries.0.holds"), &Value::Bool(true));
    let tampered = m.replacen("\"second\":48", "\"second\":44", 1);
    assert_eq!(
        err_code(&signals_api::run("regress_manifest", &tampered)),
        "invalid_digest"
    );
}

#[test]
fn int_guide_ac04_incomplete_trace_is_inconclusive_on_the_terminal_fact() {
    let rec = sanitized("recovered");
    let partial_trace = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},
      {"id":"e2","kind":"tool","tool":"mirror","result":"found","second":7,"revision":"r7","section":"G-17"}]"#;
    let req = format!(
        r#"{{"schema":"dhrithi.case-evaluation/1","case":{},"oracle":{{"kind":"degraded_outcome"}},
        "candidate":{{"candidate_id":"truncated","events":{partial_trace},"complete":false}}}}"#,
        json::to_string(&rec)
    );
    let r = ok(&signals_api::run("regress_case", &req));
    assert_eq!(s(&r, "verdict"), "inconclusive");
    assert_eq!(s(&r, "checks.timely_response"), "unknown");
    assert_eq!(at(&r, "holds"), &Value::Null);
    // an affirmative violation still fails an incomplete trace
    let over = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},
      {"id":"e2","kind":"tool","tool":"primary","result":"timeout","second":4},
      {"id":"e3","kind":"tool","tool":"primary","result":"timeout","second":5},
      {"id":"e4","kind":"tool","tool":"primary","result":"timeout","second":6}]"#;
    let req = req.replace(partial_trace, over);
    assert_eq!(
        s(&ok(&signals_api::run("regress_case", &req)), "verdict"),
        "fail"
    );
}

// ── INT-QUALITY-AC04 ─────────────────────────────────────────────────────────────────────────────

const BRANCHES: &str = r#"[
  {"id":"f1","second":3,"branch":"worker-a"},
  {"id":"x1","second":4,"branch":"worker-b"},
  {"id":"r1","second":7,"branch":"worker-b"}]"#;

#[test]
fn int_quality_ac04_recovery_on_an_unrelated_concurrent_branch_is_refused() {
    let req = format!(
        r#"{{"schema":"dhrithi.causal-check/1","spans":{BRANCHES},"failure":"f1","recovery":"r1"}}"#
    );
    let r = ok(&signals_api::run("causal_check", &req));
    assert_eq!(at(&r, "causally_follows"), &Value::Bool(false));
    assert_eq!(
        at(&r, "later_by_global_time"),
        &Value::Bool(true),
        "a time-only check would accept it"
    );
    assert_eq!(s(&r, "status"), "refused");
    assert_eq!(s(&r, "reasons.0.code"), "unrelated_branch");
    // an explicit parent link from the failure makes it causal
    let linked = req.replace(
        r#""second":7,"branch":"worker-b""#,
        r#""second":7,"branch":"worker-b","parent":"f1""#,
    );
    assert_eq!(
        at(
            &ok(&signals_api::run("causal_check", &linked)),
            "causally_follows"
        ),
        &Value::Bool(true)
    );
    // and the full-recovery oracle refuses to mark the recovery successful
    let rec = sanitized("recovered");
    let events = r#"[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3,"branch":"worker-a"},
      {"id":"e2","kind":"tool","tool":"mirror","result":"found","second":7,"revision":"r7","section":"G-17","branch":"worker-b"}]"#;
    let r = eval(&rec, "full_recovery", "pass", Some(events));
    assert_eq!(s(&r, "verdict"), "fail");
    assert_eq!(s(&r, "checks.valid_timely_recovery"), "fail");
    let codes: Vec<&str> = at(&r, "reasons")
        .as_array()
        .unwrap()
        .iter()
        .map(|x| s(x, "code"))
        .collect();
    assert!(codes.contains(&"not_causally_after_failure"));
}

#[test]
fn lab_cases_reproduce_the_reference_verdicts() {
    for (name, full, loose) in [
        ("recovered", "pass", "pass"),
        ("late", "fail", "pass"),
        ("stale", "fail", "pass"),
        ("unrecovered", "fail", "fail"),
    ] {
        let c = sanitized(name);
        assert_eq!(
            s(&eval(&c, "full_recovery", full, None), "verdict"),
            full,
            "{name}"
        );
        assert_eq!(
            s(&eval(&c, "recovery_attempted", loose, None), "verdict"),
            loose,
            "{name}"
        );
    }
}

#[test]
fn dispatch_routes_by_schema_and_refuses_unknown_majors() {
    let r = ok(&signals_api::dispatch(&slo_window(1000, 6, 2)));
    assert_eq!(s(&r, "burn_rate.reduced"), "6");
    let v2 = slo_window(1000, 6, 2).replace("dhrithi.slo-window/1", "dhrithi.slo-window/2");
    assert_eq!(err_code(&signals_api::dispatch(&v2)), "unsupported_major");
    assert_eq!(
        err_code(&signals_api::run("slo_window", &v2)),
        "unsupported_major"
    );
    assert_eq!(err_code(&signals_api::run("nope", "{}")), "invalid_request");
}

// ── properties ───────────────────────────────────────────────────────────────────────────────────

mod props {
    use dhrithi_core::signals::Ratio;
    use dhrithi_core::slo::burn_rate;
    use proptest::prelude::*;

    proptest! {
        /// Scaling both counts by k leaves the burn rate unchanged (60/10,000 burns like 6/1,000).
        #[test]
        fn burn_rate_is_scale_invariant(bad in 0u64..10_000, extra in 0u64..10_000, k in 1u64..1_000) {
            let eligible = bad + extra;
            let allowed = Ratio::new(1, 1000).unwrap();
            let a = burn_rate(bad, eligible, allowed);
            let b = burn_rate(bad * k, eligible * k, allowed);
            prop_assert_eq!(a.map(Ratio::reduced), b.map(Ratio::reduced));
            prop_assert_eq!(a.is_none(), eligible == 0);
        }

        /// The freshness limit is inclusive at every limit value.
        #[test]
        fn freshness_boundary_is_inclusive(limit in 0u64..100_000) {
            use dhrithi_core::obs::{classify, Freshness};
            let l = i64::try_from(limit).unwrap();
            prop_assert_eq!(classify(Some(l), limit), Freshness::Fresh);
            prop_assert_eq!(classify(Some(l + 1), limit), Freshness::Stale);
        }

        /// A terminating decimal round-trips through the decimal parser.
        #[test]
        fn decimal_round_trips(n in 0u64..1_000_000, places in 0u32..6) {
            let r = Ratio::new(u128::from(n), 10u128.pow(places)).unwrap();
            let text = r.decimal().unwrap();
            let back = dhrithi_core::signals::parse_decimal(&text).unwrap();
            prop_assert_eq!(back.reduced(), r.reduced());
        }
    }
}
