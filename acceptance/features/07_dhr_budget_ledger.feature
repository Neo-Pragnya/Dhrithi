@cap_dhr_budget
Feature: The root-run budget ledger
  Reservations against a shared root-run budget are atomic in the SQLite store, survive across processes,
  replay identical retries, refuse a reused key with a different request, and count a dispatched attempt once.

  Background:
    Given a fresh project from fixture "ledger"

  Scenario: DHR-BUDGET-AC01 the fourth reservation against a limit of three is rejected and not counted
    When I run "dhrithi budget grant-epoch --run guide-17 --lease lease-a --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "epoch" equals 1
    When I run "dhrithi budget reserve reserve-k1.json --store ledger.db --tenant tenant-a > /dev/null && dhrithi budget reserve reserve-k2.json --store ledger.db --tenant tenant-a > /dev/null && dhrithi budget reserve reserve-k3.json --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "used" equals 3
    When I run "dhrithi budget reserve reserve-k4.json --store ledger.db --tenant tenant-a"
    Then the exit code is 1
    And the JSON output at "status" equals "rejected"
    And the JSON output at "new_reservation" equals false
    And the JSON output at "used" equals 3

  Scenario: DHR-BUDGET-AC02 DHR-BUDGET-AC03 a retry replays and a changed request under the same key conflicts
    When I run "dhrithi budget reserve reserve-k1.json --store ledger.db --tenant tenant-a"
    Then it succeeds
    When I run "dhrithi budget reserve reserve-k1-retry.json --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "status" equals "replay"
    And the JSON output at "new_reservation" equals false
    And the JSON output at "used" equals 1
    When I run "dhrithi budget reserve reserve-k1-changed.json --store ledger.db --tenant tenant-a"
    Then the exit code is 1
    And the JSON output at "status" equals "identity_conflict"
    And the JSON output at "used" equals 1

  Scenario: DHR-BUDGET-AC04 a timeout after dispatch is counted once and stays terminal
    When I run "dhrithi budget reserve reserve-k1.json --store ledger.db --tenant tenant-a > /dev/null && dhrithi budget observe settle-k1-dispatched.json --store ledger.db --tenant tenant-a"
    Then it succeeds
    When I run "dhrithi budget observe settle-k1-timeout.json --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "terminal" equals "timeout"
    And the JSON output at "used" equals 1
    When I run "dhrithi budget observe settle-k1-succeeded.json --store ledger.db --tenant tenant-a"
    Then the exit code is 1
    And the JSON output at "status" equals "terminal_conflict"
    When I run "dhrithi budget state --run guide-17 --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "ledgers[0].used" equals 1
    And the JSON output at "reservations[0].terminal" equals "timeout"

  @adversarial
  Scenario: A stale worker is fenced after a higher epoch is granted
    When I run "dhrithi budget grant-epoch --run guide-17 --lease lease-a --store ledger.db --tenant tenant-a > /dev/null && dhrithi budget grant-epoch --run guide-17 --lease lease-a --store ledger.db --tenant tenant-a"
    Then it succeeds
    And the JSON output at "epoch" equals 2
    When I run "dhrithi budget reserve reserve-k5-stale.json --store ledger.db --tenant tenant-a"
    Then the exit code is 1
    And the JSON output at "status" equals "fenced"
