@cap_dhr_compile
Feature: Compiling an obligation into a contract bundle
  A requirement set compiles deterministically into the v1 bundle, and a target that measures another quantity is
  reported unsupported with the mismatched field named.

  Background:
    Given a fresh project

  Scenario: DHR-COMPILE-AC01 the fixture requirement compiles to the fixture bundle and admits the third attempt
    When I run "dhrithi compile requirements.json --release guide-r7"
    Then it succeeds
    And the JSON output at "bundle_sha256" equals "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
    And the JSON output at "bundle.rules[0].limit_inclusive" equals 3
    When I run "dhrithi admission --current 2 --increment 1 --limit 3"
    Then it succeeds
    And the JSON output at "action" equals "admit_before_dispatch"

  Scenario: DHR-COMPILE-AC02 a completed-calls target is unsupported with the unit named
    When I run "dhrithi target --bundle contract.json --target target-completed-calls.json"
    Then the exit code is 1
    And the JSON output at "rules[0].outcome" equals "unsupported"
    And the JSON output at "rules[0].mismatches[0].field" equals "unit"

  @adversarial
  Scenario: DHR-COMPILE-AC03 duplicate rule IDs are rejected before a bundle exists
    When I run:
      """
      python -c 'import json; r=json.load(open("requirements.json")); r["obligations"]*=2; json.dump(r, open("dup.json","w"))'
      dhrithi compile dup.json --release guide-r7
      """
    Then the exit code is 2
    And the JSON output at "error.code" equals "duplicate_rule_id"

  Scenario: DHR-COMPILE-AC04 another deployment's receipt stays out of the numerator
    When I run "dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-02"
    Then the exit code is 1
    And the JSON output at "status" equals "identity_mismatch"
    And the JSON output at "preventive.covered" equals 0
    And the JSON output at "preventive.total" equals 1
