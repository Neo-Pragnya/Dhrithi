# Reason codes

Every rejection carries a stable `code` (and each issue inside it has its own `code` and a JSON path such as
`$.rules[0].limit_inclusive`). A code is never renamed or reused with another meaning. The **family** picks the
Python exception: `validation` → `ValidationError`, `compile` → `CompileError`, `unsupported_version` →
`UnsupportedVersionError`, `store` → `StoreError`.

## Strict reader (family `validation`)

| Code | Meaning |
| --- | --- |
| `invalid_json` | Not JSON: syntax error, trailing data, NaN, a control character in a string |
| `duplicate_key` | An object repeats a key |
| `float_not_allowed` | A number has a fraction or an exponent |
| `non_ascii_string` | A string or key holds a character outside ASCII, raw or escaped |
| `unsafe_integer` | An integer outside ±9,007,199,254,740,991 |
| `input_too_large` | Larger than the size bound (1 MiB per record, 16 MiB per batch) |
| `nesting_too_deep` | Arrays and objects nested deeper than 32 |

## Records (family `validation`, except `unsupported_major`)

| Code | Meaning |
| --- | --- |
| `unsupported_major` | `schema` is missing or names a kind or major this reader does not support (family `unsupported_version`) |
| `not_an_object` | A record or nested item is not an object |
| `missing_field` | A required field is absent |
| `unknown_field` | A field outside the closed schema |
| `invalid_type` | Wrong JSON type |
| `invalid_identifier` | Not `^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$` |
| `invalid_digest` | Not 64 lowercase hex characters |
| `invalid_value` | Outside the field's constant or enumeration |
| `out_of_range` | An integer outside the field's range |
| `invalid_time` | Not a calendar-valid UTC instant in whole seconds ending in `Z` (offsets are refused) |
| `empty_array` | An array that needs at least one item is empty |
| `duplicate_rule_id` | Two rules, claims or checks share an identifier |
| `action_contradicts_limit` | A decision's action disagrees with `current + requested_increment <= limit_inclusive` |

## Compilation (family `compile`)

| Code | Meaning |
| --- | --- |
| `unresolved_source` | An obligation names an undeclared source |
| `ambiguous_source` | A source declared twice with different revisions |
| `ambiguous_boundary` | An obligation does not say whether its bound is inclusive |
| `unsupported_comparison` | A comparison other than `<=` or `<` |
| `unsatisfiable_bound` | No non-negative count satisfies the bound (for example `< 0`) |
| `unsupported_unit` | A unit the v1 contract cannot express |
| `unsupported_scope` | A scope the v1 contract cannot express |
| `unsupported_enforcement_point` | An enforcement point the v1 contract cannot express |
| `unsupported_mode` | A required mode the v1 contract cannot express |

## Store and import

| Code | Family | Meaning |
| --- | --- | --- |
| `out_of_scope` | `store` | The event belongs to another deployment than the store is pinned to |
| `bundle_join_failed` | `validation` | The event does not join to the bundle it was imported against |
| `store_format_unsupported` | `unsupported_version` | The store file was written by a newer format |
| `store_failure` | `store` | The embedded store failed (I/O, locking, corruption) |
| `store_scope_mode_mismatch` | `store` | The tenant is used pinned in this store and the handle is unpinned, or the reverse; the message names the recorded mode. Also refuses writes for a tenant whose older data holds both modes (see [open question 2](../open-questions.md)) |
| `invalid_request` | `validation` | A request argument has the wrong shape |

## Coverage reasons

Coverage reports are results, not errors. Their `reasons` use: `identity_mismatch` (with the `field`:
`bundle_sha256`, `release_id`, `subject` or `deployment_id`) and `unknown_rule_claimed`. A receipt with an
unsupported major gives the status `unsupported_major` and no ratios.


## Budget ledger and evidence manifest

| Code | Family | Meaning |
| --- | --- | --- |
| `unsupported_budget_unit` | `validation` | A reservation names a budget unit that is typed but not supported in this release (only `reserved_attempts` is) |
| `budget_limit_mismatch` | `validation` | A reservation's `limit_inclusive` differs from the limit this run's ledger was opened with |
| `duplicate_artifact` | `validation` | An evidence manifest lists the same artifact name twice |
| `unsafe_path` | `validation` | A manifest path is absolute, climbs out of the manifest directory or is otherwise not a plain relative path |

Reservation and settlement outcomes (`admitted`, `rejected`, `replay`, `identity_conflict`, `fenced`; `recorded`,
`duplicate`, `terminal_conflict`, `invalid_state`, `unknown_action`) and verifier findings are results, not errors:
see [Budget ledger](budget-ledger.md) and [Evidence manifest and offline verifier](provenance.md).
