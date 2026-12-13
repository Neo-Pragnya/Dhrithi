@cap_int_release
Feature: Offline validation with only the wheel installed
  With no numeric backend, no Ananke and no credentials, the installed package validates the v1 fixture and passes
  every vendored conformance vector.

  Scenario: INT-RELEASE-AC02 the vendored vectors pass through the adapter with no numeric backend present
    When I run:
      """
      python -c 'import importlib.util as u, sys; sys.exit(any(u.find_spec(m) for m in ("numpy", "samya", "ananke")))'
      """
    Then it succeeds
    When I run "python $REPO/conformance/run.py"
    Then it succeeds
    And the JSON output at "passing_vectors" equals 16

  Scenario: The conformance-adapter subcommand answers one runner request
    When I run "dhrithi conformance-adapter" with input:
      """
      {"operation": "decision", "input": {"current": 2, "increment": 1, "limit": 3}}
      """
    Then it succeeds
    And the JSON output at "action" equals "admit_before_dispatch"
