@cap_dhr_wire
Feature: Coverage and decision import
  Identity binds before semantics; a redelivery is a duplicate or a conflict, and the store keeps the first payload
  across separate processes.

  Background:
    Given a fresh project

  Scenario: DHR-WIRE-AC01 a matching receipt is a supported capability claim
    When I run "dhrithi coverage --bundle contract.json --receipt receipt.json --deployment guide-canary-01"
    Then it succeeds
    And the JSON output at "status" equals "supported"
    And the JSON output at "evidence.complete" equals "not_assessed"

  Scenario: DHR-WIRE-AC02 an observe-only receipt is shape-valid but not preventive coverage
    When I run "dhrithi validate receipt-observe.json"
    Then it succeeds
    When I run "dhrithi coverage --bundle contract.json --receipt receipt-observe.json --deployment guide-canary-01"
    Then the exit code is 1
    And the JSON output at "status" equals "insufficient_coverage"
    And the JSON output at "rules[0].assessment" equals "observe_only"

  Scenario: DHR-WIRE-AC03 DHR-WIRE-AC04 redelivery across processes keeps the first payload
    When I run "dhrithi import --store evidence.db --tenant t decision.json"
    Then it succeeds
    And the JSON output at "results[0].status" equals "accepted"
    When I run "dhrithi import --store evidence.db --tenant t decision.json"
    Then it succeeds
    And the JSON output at "results[0].status" equals "duplicate"
    And the JSON output at "results[0].receipt.sequence" equals 1
    When I run "dhrithi import --store evidence.db --tenant t decision-conflict.json"
    Then the exit code is 1
    And the JSON output at "results[0].status" equals "conflict"
    And the JSON output at "results[0].conflict.original_sequence" equals 1

  @adversarial
  Scenario: DHR-WIRE-AC05 an unknown major is rejected before semantic evaluation
    When I run "dhrithi coverage --bundle contract.json --receipt receipt-v2.json --deployment guide-canary-01"
    Then the exit code is 1
    And the JSON output at "status" equals "unsupported_major"
    And the JSON output at "reasons[0].code" equals "unsupported_major"
