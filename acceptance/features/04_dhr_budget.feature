@cap_dhr_budget
Feature: The inclusive admission boundary
  current + increment <= limit admits; a rejected request leaves the used count unchanged.

  Scenario: DHR-BUDGET-AC01 the fourth of three attempts is rejected before dispatch
    When I run "dhrithi admission --current 3 --increment 1 --limit 3"
    Then the exit code is 1
    And the JSON output at "action" equals "reject_before_dispatch"
    And the JSON output at "used_after" equals 3
