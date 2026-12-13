@cap_wire_profile
Feature: The strict v1 wire profile
  Canonical bytes reproduce the fixture bundle digest, and out-of-profile input is rejected with a stable code.

  Background:
    Given a fresh project

  Scenario: The fixture bundle digest is reproduced
    When I run "dhrithi digest contract.json"
    Then it succeeds
    And the JSON output at "sha256" equals "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"

  Scenario: The three wire examples are valid v1 records
    When I run "dhrithi validate contract.json"
    Then it succeeds
    And the JSON output at "kind" equals "contract"
    When I run "dhrithi validate receipt.json"
    Then it succeeds
    When I run "dhrithi validate decision.json"
    Then it succeeds

  @adversarial
  Scenario: Duplicate keys are rejected before anything is digested
    Given the file "dup.json" with content:
      """
      {"schema": "dhrithi.contract/1", "schema": "dhrithi.contract/1"}
      """
    When I run "dhrithi digest dup.json"
    Then the exit code is 2
    And the JSON output at "error.code" equals "duplicate_key"

  @adversarial
  Scenario: Floats and calendar-invalid times are outside the profile
    Given the file "float.json" with content:
      """
      {"a": 1.5}
      """
    When I run "dhrithi digest float.json"
    Then the exit code is 2
    And the JSON output at "error.code" equals "float_not_allowed"
    When I run:
      """
      python -c 'import json; d=json.load(open("decision.json")); d["time"]="2026-02-30T00:00:00Z"; json.dump(d, open("bad.json","w"))'
      dhrithi validate bad.json
      """
    Then the exit code is 1
    And the JSON output at "issues[0].code" equals "invalid_time"
