@cap_int_quality
Feature: Hard-gate verdict aggregation
  A proven failure outranks missing evidence, which outranks a pass; advisory scores never change the status.

  Background:
    Given a fresh project

  Scenario: INT-QUALITY-AC01 a high advisory score does not rescue a failed hard rule
    Given the file "v.json" with content:
      """
      {"mandatory": [{"check_id": "authorized-revision", "status": "fail"}, "pass"],
       "advisory": [{"name": "semantic-relevance", "value": "0.99"}]}
      """
    When I run "dhrithi verdict v.json"
    Then the exit code is 1
    And the JSON output at "status" equals "fail"

  Scenario: INT-QUALITY-AC02 missing evidence is inconclusive and the check is named
    Given the file "v.json" with content:
      """
      {"mandatory": ["pass", {"check_id": "trace-complete", "status": "unknown"}]}
      """
    When I run "dhrithi verdict v.json"
    Then the exit code is 3
    And the JSON output at "missing[0]" equals "trace-complete"
