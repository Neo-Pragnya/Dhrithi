@cap_dhr_provenance
Feature: Release evidence verified offline
  One manifest and the files it names are enough to resolve which bundle a deployment ran, and the verifier keeps
  missing evidence, unreadable evidence and contradictory evidence apart.

  Background:
    Given a fresh project from fixture "ledger"

  Scenario: DHR-PROVENANCE-AC01 an old deployment's trace resolves its own bundle and receipt
    When I run "dhrithi verify evidence"
    Then it succeeds
    And the JSON output at "status" equals "verified"
    And the JSON output at "joins[0].receipt" equals "receipt-a"
    And the JSON output at "joins[0].limit_inclusive" equals 3

  Scenario: DHR-PROVENANCE-AC02 a changed rule under a retained digest is an integrity conflict
    Given the file "evidence/bundles/a.json" with content:
      """
      {"schema": "dhrithi.contract/1", "subject": "guide-agent", "release_id": "guide-r7", "rules": [{"rule_id": "retrieval-attempt-ceiling", "source_id": "GUIDE-17@r7", "operation": "retrieve", "scope": "root_run", "unit": "reserved_attempts", "enforcement_point": "before_dispatch", "required_mode": "enforce", "limit_inclusive": 2}]}
      """
    When I run "dhrithi verify evidence/manifest.json"
    Then the exit code is 1
    And the JSON output at "status" equals "integrity_conflict"
    And the output contains "receipt_bundle_mismatch"

  Scenario: DHR-PROVENANCE-AC03 a missing bundle is missing evidence with its expected identity
    When I run "rm evidence/bundles/a.json && dhrithi verify evidence"
    Then the exit code is 3
    And the JSON output at "status" equals "missing_evidence"
    And the JSON output at "findings[0].code" equals "artifact_missing"
    And the JSON output at "findings[0].expected.path" equals "bundles/a.json"

  @adversarial
  Scenario: DHR-PROVENANCE-AC04 a duplicate key is rejected before any digest
    Given the file "evidence/receipts/a.json" with content:
      """
      {"schema": "dhrithi.receipt/1", "producer": "fixture-runtime", "producer": "other-runtime", "deployment_id": "guide-canary-01", "subject": "guide-agent", "release_id": "guide-r7", "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7", "coverage": [{"rule_id": "retrieval-attempt-ceiling", "operation": "retrieve", "scope": "root_run", "unit": "reserved_attempts", "enforcement_point": "before_dispatch", "mode": "enforce"}]}
      """
    When I run "dhrithi verify evidence"
    Then the exit code is 1
    And the JSON output at "status" equals "invalid_evidence"
    And the JSON output at "findings[0].actual.code" equals "duplicate_key"
    And the JSON output at "findings[0].actual.sha256" equals null

  @cap_int_release
  Scenario: INT-RELEASE-AC03 a scope change with the same field names requires an explicit migration
    When I run "dhrithi diff evidence/bundles/a.json bundle-scope-worker.json"
    Then the exit code is 1
    And the JSON output at "status" equals "migration_required"
    And the JSON output at "uncovered[0].field" equals "scope"
    When I run "dhrithi diff evidence/bundles/a.json bundle-scope-worker.json --migration migration-scope.json"
    Then it succeeds
    And the JSON output at "status" equals "migrated"

  @cap_int_release
  Scenario: INT-RELEASE-AC04 incompatible artifacts name the dependency and digest that failed
    Given the file "evidence/reports/gate.txt" with content:
      """
      7/8 pass
      """
    When I run "dhrithi verify evidence"
    Then the exit code is 1
    And the output contains "digest_mismatch"
