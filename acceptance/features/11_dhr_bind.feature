@cap_dhr_bind
Feature: Pinned capability binding under each grant
  The same capability digest binds under a full grant and is rejected, naming the missing scope, under a
  narrower one; an unknown protocol major leaves the binding unresolved.

  Background:
    Given a fresh project

  Scenario: DHR-BIND-AC01 one grant binds, the narrower one is rejected naming the scope
    Given the file "bind.json" with content:
      """
      {"schema":"dhrithi.bind-request/1","host":{"supported_protocol_majors":[1]},"pins":{"capability_id":"guide-retrieval","capability_sha256":"1111111111111111111111111111111111111111111111111111111111111111","protocol_major":1,"bundle_sha256":"259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"},"artifact":{"capability_id":"guide-retrieval","capability_sha256":"1111111111111111111111111111111111111111111111111111111111111111","protocol_major":1,"operations":[{"operation_id":"read-section","requires_scopes":["corpus.read","feedback.read"],"mandatory":true}]},"runtime":{"deployment_id":"dep-b","loaded_bundle_sha256":"259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7","operations":["read-section"]},"grants":[{"grant_id":"grant-a","scopes":["corpus.read","feedback.read"]},{"grant_id":"grant-b","scopes":["corpus.read"]}]}
      """
    When I run "dhrithi bind bind.json"
    Then the exit code is 1
    And the JSON output at "bindings[0].status" equals "bound"
    And the JSON output at "bindings[1].status" equals "rejected"
    And the JSON output at "bindings[1].reasons[0].scope" equals "feedback.read"
    And the JSON output at "supported_majors" equals [1]
