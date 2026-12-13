@cap_dhr_obs
Feature: Observation windows over captured counters and events
  Counter deltas keep their denominator, freshness is inclusive against the request's as_of clock, an
  undetailed counter reset withholds the rate, and a missing capture time is never filled in.

  Background:
    Given a fresh project

  Scenario: DHR-OBS-AC01 DHR-OBS-AC02 a fresh window projects 2/100 with its denominator
    Given the file "window.json" with content:
      """
      {"schema":"dhrithi.obs-window/1","window_id":"w1","signal":"guide-search","start":"2026-01-01T00:00:00Z","end":"2026-01-01T00:05:00Z","as_of":"2026-01-01T00:05:30Z","freshness":{"profile_id":"replay-small","version":1,"max_age_s":30},"requests":{"start":{"value":1000,"observed_at":"2026-01-01T00:00:00Z"},"end":{"value":1100,"observed_at":"2026-01-01T00:05:00Z"}},"errors":{"start":{"value":50,"observed_at":"2026-01-01T00:00:00Z"},"end":{"value":52,"observed_at":"2026-01-01T00:05:00Z"}}}
      """
    When I run "dhrithi obs window.json"
    Then it succeeds
    And the JSON output at "status" equals "measured"
    And the JSON output at "error_fraction.denominator" equals 100
    And the JSON output at "error_fraction.decimal" equals "0.02"
    And the JSON output at "counters.requests.end.age_s" equals 30

  Scenario: DHR-OBS-AC03 a reset with no details marks the interval incomplete
    Given the file "reset.json" with content:
      """
      {"schema":"dhrithi.obs-window/1","window_id":"w2","signal":"guide-search","start":"2026-01-01T00:00:00Z","end":"2026-01-01T00:05:00Z","as_of":"2026-01-01T00:05:10Z","freshness":{"profile_id":"replay-small","version":1,"max_age_s":30},"requests":{"start":{"value":1100,"observed_at":"2026-01-01T00:00:00Z"},"end":{"value":15,"observed_at":"2026-01-01T00:05:00Z"}},"errors":{"start":{"value":52,"observed_at":"2026-01-01T00:00:00Z"},"end":{"value":52,"observed_at":"2026-01-01T00:05:00Z"}}}
      """
    When I run "dhrithi obs reset.json"
    Then the exit code is 3
    And the JSON output at "status" equals "incomplete"
    And the JSON output at "error_fraction" equals null
    And the JSON output at "issues[0].code" equals "counter_reset_without_details"

  Scenario: DHR-OBS-AC04 an event with no capture time gets a typed issue, not the import time
    Given the file "events.json" with content:
      """
      {"schema":"dhrithi.obs-events/1","source":"guide-adapter","deployments":[{"deployment_id":"rel-1","active_from":"2026-01-01T00:00:00Z"},{"deployment_id":"rel-2","active_from":"2026-01-01T00:10:00Z"}],"events":[{"event_id":"e1","captured_at":"2026-01-01T00:09:58Z","received_at":"2026-01-01T00:10:04Z"},{"event_id":"e2","received_at":"2026-01-01T00:10:05Z"}]}
      """
    When I run "dhrithi obs events.json"
    Then the exit code is 3
    And the JSON output at "events[0].deployment_id" equals "rel-1"
    And the JSON output at "events[0].received_at" equals "2026-01-01T00:10:04Z"
    And the JSON output at "events[1].event_time" equals null
    And the JSON output at "events[1].quality[0].code" equals "missing_event_time"
