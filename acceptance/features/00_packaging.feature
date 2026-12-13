@cap_packaging
Feature: The package installs cleanly
  The wheel installs with no runtime dependency, exposes the dhrithi command and reports the version being released.

  Scenario: The CLI reports the version being released
    When I run "dhrithi --version"
    Then it succeeds
    And the output names the package version

  Scenario: python -m dhrithi is the same command
    When I run "python -m dhrithi --version"
    Then it succeeds
    And the output names the package version

  Scenario: The help lists every subcommand
    When I run "dhrithi --help"
    Then it succeeds
    And the output contains each of:
      """
      validate
      digest
      compile
      target
      coverage
      import
      admission
      verdict
      conformance-adapter
      """

  Scenario: The installed distribution declares no runtime dependency
    When I run:
      """
      python -c 'import importlib.metadata as m; print(m.requires("dhrithi"))'
      """
    Then it succeeds
    And the output contains "None"
