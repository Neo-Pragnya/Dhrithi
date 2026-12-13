@cap_dhr_slo
Feature: SLO windows, multi-window alerts and fault experiments from counts
  The burn rate is exact and keeps its counts; zero traffic has no number; a both-windows policy clears when
  the short window clears; an aborted experiment reports the cohort it actually exposed.

  Background:
    Given a fresh project

  Scenario: DHR-SLO-AC01 six bad of one thousand at 99.9% burns at exactly 6
    Given the file "w.json" with content:
      """
      {"schema":"dhrithi.slo-window/1","definition":{"sli_id":"guide-good","version":2,"eligibility":"authorized","good_event":"timely complete cited"},"objective":"0.999","window":{"window_id":"w","start":"2026-01-01T00:00:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7","sli_id":"guide-good","sli_version":2,"eligible":1000,"bad":6}}
      """
    When I run "dhrithi slo w.json"
    Then it succeeds
    And the JSON output at "burn_rate.reduced" equals "6"
    And the JSON output at "window.counts.bad" equals 6
    And the JSON output at "window.counts.eligible" equals 1000

  Scenario: DHR-SLO-AC02 zero eligible requests are insufficient traffic
    Given the file "w0.json" with content:
      """
      {"schema":"dhrithi.slo-window/1","definition":{"sli_id":"guide-good","version":2,"eligibility":"authorized","good_event":"timely complete cited"},"objective":"0.999","window":{"window_id":"w","start":"2026-01-01T00:00:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7","sli_id":"guide-good","sli_version":2,"eligible":0,"bad":0}}
      """
    When I run "dhrithi slo w0.json"
    Then the exit code is 3
    And the JSON output at "status" equals "insufficient_traffic"
    And the JSON output at "burn_rate" equals null

  Scenario: DHR-SLO-AC03 the short window clears while the long window breaches under a both-windows policy
    Given the file "alert.json" with content:
      """
      {"schema":"dhrithi.slo-alert/1","definition":{"sli_id":"guide-good","version":2,"eligibility":"authorized","good_event":"timely complete cited"},"objective":"0.999","policy":{"policy_id":"page-fast","version":3,"require":"both","short_threshold":"14.4","long_threshold":"14.4"},"short":{"window_id":"s","start":"2026-01-01T00:55:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7","sli_id":"guide-good","sli_version":2,"eligible":1000,"bad":1},"long":{"window_id":"l","start":"2026-01-01T00:00:00Z","end":"2026-01-01T01:00:00Z","revision":"rel-7","sli_id":"guide-good","sli_version":2,"eligible":1000,"bad":20}}
      """
    When I run "dhrithi slo alert.json"
    Then it succeeds
    And the JSON output at "short.breach" equals false
    And the JSON output at "long.breach" equals true
    And the JSON output at "condition" equals "clear"

  Scenario: DHR-SLO-AC04 an offline experiment stops at its second miss and reports the exposed cohort
    Given the file "exp.json" with content:
      """
      {"schema":"dhrithi.slo-experiment/1","experiment_id":"exp-1","environment":"offline_fixture","revision":"rel-7","clock":"synthetic","stop":{"max_misses":2},"cohorts":[{"cohort_id":"treatment","requests":["t1","t2","t3"]},{"cohort_id":"control","requests":["c1","c2","c3"]}],"observations":[{"request_id":"t1","outcome":"miss"},{"request_id":"c1","outcome":"good"},{"request_id":"t2","outcome":"miss"}]}
      """
    When I run "dhrithi slo exp.json"
    Then the exit code is 1
    And the JSON output at "status" equals "aborted"
    And the JSON output at "abort.at_request" equals "t2"
    And the JSON output at "exposed" equals 3
    And the JSON output at "planned" equals 6
