@cap_dhr_regress
Feature: Incident to regression case
  The sanitizer keeps only allowlisted fields; the historical characterization of the late mirror keeps
  failing the full-recovery oracle.

  Background:
    Given a fresh project

  Scenario: DHR-REGRESS-AC01 the late mirror case is sanitized and still fails the full-recovery oracle
    Given the file "candidate.json" with content:
      """
      {"schema":"dhrithi.regression-candidate/1","candidate_id":"late","synthetic_request":"Find guide section G-17","incident":{"incident_ids":["inc-1"],"run_id":"run-late","release_id":"guide-r7","bundle_sha256":"259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"},"raw":{"prompt":"private words","events":[{"id":"e1","kind":"tool","tool":"primary","result":"timeout","second":3},{"id":"e2","kind":"tool","tool":"mirror","result":"found","second":48,"revision":"r7","section":"G-17"}],"known_sections":["G-17"],"rules":{"max_calls":3,"allowed":["primary","mirror"],"deadline_s":45,"guide_revision":"r7"}}}
      """
    When I run "dhrithi regress candidate.json"
    Then it succeeds
    And the JSON output at "dropped_fields" equals ["$.raw.prompt"]
    And the output does not contain "private words"
