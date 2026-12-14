"""Every reason code, produced for real: one small input per code, and what Dhrithi says about it.

Each case is a function whose first docstring line says what triggers the code and whose "Fix:" line says what to
do. Running the script calls each case and prints the code, its family, how it reaches you (an issue in a
validation report, or the exception raised), the JSON path and the message. The docs' reason-code reference,
troubleshooting page and reason-code finder are built from these cases. All inputs are synthetic.
"""

import copy
import inspect
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

import dhrithi

DATA = Path(__file__).resolve().parent / "data"
BUNDLE = json.loads((DATA / "contract.json").read_text(encoding="utf-8"))
RECEIPT = json.loads((DATA / "receipt.json").read_text(encoding="utf-8"))
DECISION = json.loads((DATA / "decision.json").read_text(encoding="utf-8"))
REQUIREMENTS = json.loads((DATA / "requirements.json").read_text(encoding="utf-8"))


LAST_INPUT = []


def check(record):
    """dhrithi.validate, remembering the input so main() can also show which exception a raising call gives."""
    LAST_INPUT[:] = [record]
    return dhrithi.validate(record)


def raising_twin(record):
    """Pass the same input to a call that raises instead of reporting; return (exception class name, call) or None."""
    try:
        doc = dhrithi.loads_strict(record if isinstance(record, str) else json.dumps(record))
    except dhrithi.DhrithiError as exc:
        return type(exc).__name__, "dhrithi.loads_strict", exc.code
    schema = doc.get("schema", "") if isinstance(doc, dict) else ""
    call = (
        "dhrithi.record_event"
        if schema.startswith("dhrithi.decision/")
        else "dhrithi.assess_coverage"
    )
    try:
        if schema.startswith("dhrithi.receipt/"):
            dhrithi.assess_coverage(BUNDLE, doc, "guide-canary-01")
        elif schema.startswith("dhrithi.decision/"):
            dhrithi.record_event(dhrithi.EvidenceStore.memory("acme"), doc)
        else:
            dhrithi.assess_coverage(doc, RECEIPT, "guide-canary-01")
    except dhrithi.DhrithiError as exc:
        return type(exc).__name__, call, exc.code
    try:  # a record that read as profile JSON but is no coverage input: import it as a decision event
        dhrithi.record_event(dhrithi.EvidenceStore.memory("acme"), record)
    except dhrithi.DhrithiError as exc:
        return type(exc).__name__, "dhrithi.record_event", exc.code
    return None


def bundle(**rule_changes):
    """A fresh copy of the example bundle, with changes to its one rule."""
    b = copy.deepcopy(BUNDLE)
    b["rules"][0].update(rule_changes)
    return b


def requirements(**obligation_changes):
    """A fresh copy of the example requirement set, with changes to its one obligation."""
    r = copy.deepcopy(REQUIREMENTS)
    r["obligations"][0].update(obligation_changes)
    return r


def reservation(**changes):
    """A dhrithi.reservation/1 request for the example bundle's rule."""
    req = dhrithi.ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=RECEIPT["bundle_sha256"],
        run_id="run-1",
        trace_id="trace-1",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key="retrieve-1",
        action_id="action-1",
        lease_id="lease-1",
        epoch=1,
        worker_id="worker-a",
        limit_inclusive=3,
        time="2026-01-01T00:00:00Z",
    ).to_json()
    req.update(changes)
    return req


# ── strict reader ────────────────────────────────────────────────────────────────────────────


def invalid_json():
    """The text is not JSON (here: a trailing comma).
    Fix: produce the record with a JSON library instead of by hand; check for trailing commas, NaN and control characters."""
    return check('{"schema": "dhrithi.contract/1",}')


def duplicate_key():
    """An object repeats a key, so the reader cannot know which value is meant.
    Fix: write each key once. Many JSON libraries silently keep the last value; Dhrithi refuses instead."""
    return check('{"schema": "dhrithi.contract/1", "schema": "dhrithi.contract/1"}')


def float_not_allowed():
    """A number has a fraction or an exponent (here: 3.0).
    Fix: send whole numbers as integers (3, not 3.0 or 3e0). Counts and limits are always integers."""
    return check(json.dumps(BUNDLE).replace('"limit_inclusive": 3', '"limit_inclusive": 3.0'))


def non_ascii_string():
    """A string holds a character outside ASCII (here: an accented letter in the subject).
    Fix: use ASCII identifiers. Escaping the character as \\u00e9 does not help: escaped non-ASCII is refused too."""
    return check(json.dumps(bundle() | {"subject": "guide-agént"}, ensure_ascii=False))


def unsafe_integer():
    """An integer is outside +/- 9,007,199,254,740,991 (2^53 - 1), where other languages lose precision.
    Fix: keep counts and limits within the safe-integer range."""
    return check(bundle(limit_inclusive=9007199254740992))


def input_too_large():
    """The record is larger than 1 MiB (here: 1 MiB of spaces before a small object).
    Fix: records are small by design; split the data or send a digest of the large part instead."""
    return check(" " * (1024 * 1024) + "{}")


def nesting_too_deep():
    """Arrays and objects are nested more than 32 levels deep (here: 33 arrays).
    Fix: flatten the structure; no Dhrithi record needs more than a few levels."""
    return check("[" * 33 + "]" * 33)


# ── closed v1 records ─────────────────────────────────────────────────────────────────────────


def unsupported_major():
    """The schema field names a major version this reader does not read (here: dhrithi.contract/2).
    Fix: send a v1 record, or upgrade to a Dhrithi that reads the newer major. A v1 reader never guesses."""
    return check(bundle() | {"schema": "dhrithi.contract/2"})


def not_an_object():
    """A record, or an item that must be an object, is something else (here: a rule that is a number).
    Fix: each record and each rule, claim or check is a JSON object."""
    return check(bundle() | {"rules": [7]})


def missing_field():
    """A required field is absent (here: subject).
    Fix: add the field; the schema reference lists every required field per record."""
    b = bundle()
    del b["subject"]
    return check(b)


def unknown_field():
    """A field is not part of the closed schema (here: owner).
    Fix: remove the field. The schemas are closed so that a typo or an unexpected field is never ignored."""
    return check(bundle() | {"owner": "team-a"})


def invalid_type():
    """A value has the wrong JSON type (here: the limit as a string).
    Fix: send the type the schema names: "3" is a string, 3 is an integer."""
    return check(bundle(limit_inclusive="3"))


def invalid_identifier():
    """An identifier has characters outside A-Z a-z 0-9 @ . _ / - or does not start with a letter or digit (here: a space).
    Fix: use identifiers like retrieval-attempt-ceiling, at most 128 characters."""
    return check(bundle(rule_id="retrieval attempt"))


def invalid_digest():
    """A digest is not 64 lowercase hex characters (here: upper case).
    Fix: write SHA-256 digests in lowercase hex, exactly as dhrithi digest prints them."""
    return check(RECEIPT | {"bundle_sha256": RECEIPT["bundle_sha256"].upper()})


def invalid_value():
    """A value is outside the field's allowed constants (here: required_mode observe in a v1 contract).
    Fix: use one of the allowed values; a v1 contract requires enforce before_dispatch on reserved_attempts per root_run."""
    return check(bundle(required_mode="observe"))


def out_of_range():
    """An integer is outside the field's range (here: a negative limit).
    Fix: limits and current counts are 0 or more; a requested increment is 1 or more."""
    return check(bundle(limit_inclusive=-1))


def invalid_time():
    """A time is not a calendar-valid UTC instant in whole seconds ending in Z (here: 30 February).
    Fix: write times as YYYY-MM-DDTHH:MM:SSZ in UTC; offsets such as +02:00 and fractions of a second are refused."""
    return check(DECISION | {"time": "2026-02-30T00:00:00Z"})


def empty_array():
    """An array that needs at least one item is empty (here: a bundle with no rules).
    Fix: a bundle needs at least one rule and a receipt at least one claim."""
    return check(bundle() | {"rules": []})


def duplicate_rule_id():
    """Two rules (or claims, or checks) share an identifier.
    Fix: give every rule its own rule_id."""
    b = bundle()
    b["rules"].append(copy.deepcopy(b["rules"][0]))
    return check(b)


def action_contradicts_limit():
    """A decision's action disagrees with current + requested_increment <= limit_inclusive (here: 3 + 1 against 3, admitted).
    Fix: the runtime's decision is wrong, or the numbers it reported are; admit exactly when current + increment <= limit."""
    return check(DECISION | {"action": "admit_before_dispatch"})


# ── compiler ──────────────────────────────────────────────────────────────────────────────────


def unresolved_source():
    """An obligation names a source the requirement set does not declare.
    Fix: add the source with its revision to sources, or correct the obligation's source."""
    return dhrithi.compile_contract(requirements(source="GUIDE-18"), "guide-r7")


def ambiguous_source():
    """A source is declared twice with different revisions, so the rule's revision is unclear.
    Fix: declare each source once, at the revision the rule comes from."""
    r = requirements()
    r["sources"].append({"id": "GUIDE-17", "revision": "r6"})
    return dhrithi.compile_contract(r, "guide-r7")


def ambiguous_boundary():
    """An obligation's bound does not say whether the limit is inclusive (here: no comparison).
    Fix: write the comparison: <= 3 (at most 3) or < 3 (fewer than 3). Dhrithi never guesses which you meant."""
    return dhrithi.compile_contract(requirements(bound={"limit": 3}), "guide-r7")


def unsupported_comparison():
    """A comparison other than <= or < (here: >=, a minimum rather than a ceiling).
    Fix: v1 contracts express ceilings only; write the rule as an upper bound."""
    return dhrithi.compile_contract(
        requirements(bound={"comparison": ">=", "limit": 3}), "guide-r7"
    )


def unsatisfiable_bound():
    """No count of 0 or more satisfies the bound (here: < 0).
    Fix: check the rule; "fewer than 0 attempts" cannot be met by any run."""
    return dhrithi.compile_contract(requirements(bound={"comparison": "<", "limit": 0}), "guide-r7")


def unsupported_unit():
    """A unit a v1 contract cannot express (here: completed_calls).
    Fix: v1 contracts count reserved_attempts; a receipt may still claim other units honestly."""
    return dhrithi.compile_contract(requirements(unit="completed_calls"), "guide-r7")


def unsupported_scope():
    """A scope a v1 contract cannot express (here: worker).
    Fix: v1 contracts count per root_run, across every worker of the run."""
    return dhrithi.compile_contract(requirements(scope="worker"), "guide-r7")


def unsupported_enforcement_point():
    """An enforcement point a v1 contract cannot express (here: after_dispatch).
    Fix: v1 contracts require before_dispatch, the only point where a call can still be stopped."""
    return dhrithi.compile_contract(requirements(enforcement_point="after_dispatch"), "guide-r7")


def unsupported_mode():
    """A required mode a v1 contract cannot express (here: observe).
    Fix: v1 contracts require enforce; observation-only claims show up in coverage as observe_only."""
    return dhrithi.compile_contract(requirements(mode="observe"), "guide-r7")


# ── import and store ──────────────────────────────────────────────────────────────────────────


def out_of_scope():
    """An event from another deployment reaches a store pinned to one deployment.
    Fix: import each deployment's events into a store (or handle) pinned to that deployment, or use an unpinned handle."""
    store = dhrithi.EvidenceStore.memory("acme", "guide-canary-02")
    return dhrithi.record_event(store, DECISION)


def bundle_join_failed():
    """An event does not join to the bundle it is imported against (here: it reports limit 4, the bundle says 3).
    Fix: the runtime applied a different limit than the contract; import against the bundle it actually ran, or fix the runtime."""
    store = dhrithi.EvidenceStore.memory("acme")
    event = DECISION | {"limit_inclusive": 4, "action": "admit_before_dispatch"}
    return dhrithi.record_event(store, event, bundle=BUNDLE)


def store_format_unsupported():
    """The store file was written by a newer store format than this Dhrithi reads (here: format 99).
    Fix: open the file with the Dhrithi version that wrote it, or a newer one; an older build never guesses at a newer format."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "evidence.db"
        dhrithi.EvidenceStore.open(path, "acme").close()
        with sqlite3.connect(
            path
        ) as db:  # simulate a newer build's file (no Dhrithi handle is open)
            db.execute("UPDATE dhrithi_meta SET value = '99' WHERE key = 'format_version'")
        db.close()
        return dhrithi.EvidenceStore.open(path, "acme")


def store_failure():
    """The embedded store cannot do its work (here: the store path is a folder that does not exist).
    Fix: check the path, the folder's permissions and free disk space; the message says what SQLite reported."""
    return dhrithi.EvidenceStore.open("no-such-folder/evidence.db", "acme")


def store_scope_mode_mismatch():
    """A tenant was first written pinned to a deployment and is now opened unpinned (or the reverse).
    Fix: open every handle for a tenant the same way it was first used; the message names the recorded mode."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "evidence.db"
        with dhrithi.EvidenceStore.open(path, "acme", "guide-canary-01") as pinned:
            dhrithi.record_event(pinned, DECISION)
        with dhrithi.EvidenceStore.open(path, "acme") as unpinned:
            return unpinned.events()


def invalid_request():
    """A request argument has the wrong shape (here: two receipts but three deployment IDs in a batch call).
    Fix: check the arguments against the API reference; a batch takes one deployment for all, or one per item."""
    deployments = ["guide-canary-01", "guide-canary-01", "guide-canary-01"]
    return dhrithi.assess_coverage_many(BUNDLE, [RECEIPT, RECEIPT], deployments)


# ── budget ledger and evidence manifest ───────────────────────────────────────────────────────


def unsupported_budget_unit():
    """A reservation names a budget unit that is typed but not supported yet (here: billable_tokens).
    Fix: reserve reserved_attempts; the other units are reserved names for later releases."""
    store = dhrithi.EvidenceStore.memory("acme")
    return dhrithi.reserve(store, reservation(unit="billable_tokens"))


def budget_limit_mismatch():
    """A reservation's limit differs from the limit this run's ledger was opened with (here: 3, then 5).
    Fix: every reservation of one run must carry the same limit_inclusive; a changed limit means a different contract."""
    store = dhrithi.EvidenceStore.memory("acme")
    dhrithi.reserve(store, reservation())
    return dhrithi.reserve(
        store, reservation(limit_inclusive=5, action_key="retrieve-2", action_id="action-2")
    )


def duplicate_artifact():
    """An evidence manifest lists the same artifact name twice.
    Fix: give each artifact in a manifest its own name."""
    spec = dhrithi.ArtifactSpec("bundle", "contract_bundle", "contract.json")
    return dhrithi.build_manifest(DATA, "audit-1", [spec, spec])


def unsafe_path():
    """A manifest path is absolute or climbs out of the manifest's folder (here: ../secrets.json).
    Fix: list files by plain relative paths inside the manifest's folder; nothing outside it is ever read."""
    spec = dhrithi.ArtifactSpec("bundle", "contract_bundle", "../secrets.json")
    return dhrithi.build_manifest(DATA, "audit-1", [spec])


CASES = [
    invalid_json, duplicate_key, float_not_allowed, non_ascii_string, unsafe_integer, input_too_large,
    nesting_too_deep, unsupported_major, not_an_object, missing_field, unknown_field, invalid_type,
    invalid_identifier, invalid_digest, invalid_value, out_of_range, invalid_time, empty_array,
    duplicate_rule_id, action_contradicts_limit, unresolved_source, ambiguous_source, ambiguous_boundary,
    unsupported_comparison, unsatisfiable_bound, unsupported_unit, unsupported_scope,
    unsupported_enforcement_point, unsupported_mode, out_of_scope, bundle_join_failed,
    store_format_unsupported, store_failure, store_scope_mode_mismatch, invalid_request,
    unsupported_budget_unit, budget_limit_mismatch, duplicate_artifact, unsafe_path,
]  # fmt: skip


def run(case):
    """Call one case (forgetting the previous case's input); return (code, surfaced as, path, message) for the issue matching the case's name."""
    LAST_INPUT.clear()
    try:
        result = case()
    except dhrithi.DhrithiError as exc:
        issue = next((i for i in exc.issues if i.code == case.__name__), None)
        if issue is None:
            return exc.code, f"raises {type(exc).__name__}", "", exc.message
        if exc.code != issue.code:  # the code is one issue of a refusal with another top-level code
            return (
                issue.code,
                f"issue in {type(exc).__name__} {exc.code}",
                issue.path,
                issue.message,
            )
        return exc.code, f"raises {type(exc).__name__}", issue.path, issue.message
    issues = getattr(result, "issues", ())
    issue = next((i for i in issues if i.code == case.__name__), None)
    if issue is None:
        return None, f"returned {type(result).__name__}", "", "no issue with this code"
    surfaced = "issue in ValidationReport"
    twin = raising_twin(LAST_INPUT[0]) if LAST_INPUT else None
    if twin and twin[2] == issue.code:
        surfaced += f"; {twin[1]} raises {twin[0]}"
    return issue.code, surfaced, issue.path, issue.message


def describe(case):
    """(trigger, fix) from a case's docstring."""
    doc = inspect.getdoc(case) or ""
    trigger, _, fix = doc.partition("\nFix: ")
    return trigger.strip(), fix.strip()


FAMILY = {
    dhrithi.CompileError: "compile",
    dhrithi.UnsupportedVersionError: "unsupported_version",
    dhrithi.StoreError: "store",
    dhrithi.ValidationError: "validation",
}


def main():
    missing = 0
    for case in CASES:
        code, surfaced, path, message = run(case)
        if code != case.__name__:
            missing += 1
        print(f"{case.__name__}")
        print(f"  got:     {code}  ({surfaced})")
        if path:
            print(f"  path:    {path}")
        print(f"  message: {message}")
    print(f"{len(CASES) - missing} of {len(CASES)} reason codes produced")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
