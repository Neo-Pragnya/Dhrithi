# Handling security findings

| Gate | Runs | Blocks on |
| --- | --- | --- |
| `cargo deny` | `make verify`, CI | a licence outside the allow-list, a yanked crate, a wildcard version, a non-crates.io source, an advisory |
| `cargo audit` | `make audit`, CI | a RustSec advisory for a locked crate |
| `pip-audit` | CI | a known CVE in the locked Python dev environment |
| Trivy | `make trivy-scan`, CI, release | unfixed CRITICAL or HIGH findings |
| gitleaks | CI | a secret in the git history |
| `scripts/scan_dist.py` | `make scan`, release | secrets, vulnerable dependencies, bundled files without a licence, malicious-package heuristics in the wheel and sdist |

## Accepting a finding

Fix it if you can. If a finding is reviewed and accepted:

- **Distribution scan**: add it to `.scan-dist.toml` with a reason and, where the rule allows, the `paths` it is
  accepted at. Every entry has an owner and a `review_by` date; the scan blocks once the date has passed. The one
  accepted entry today is `capability-filesystem-read` in `dhrithi/cli.py`: the CLI reads the files a user names.
- **cargo deny**: change `deny.toml` with a comment naming the crate and why (for example, the LLVM exception
  licence of a PyO3 build dependency).
- **Trivy**: add the rule or CVE to `.trivyignore` with a comment.

These files, the scanners and the workflows are owned in `.github/CODEOWNERS`; changes need the owner's review.
