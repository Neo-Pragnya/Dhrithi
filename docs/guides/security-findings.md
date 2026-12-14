# Handling security findings

> **In plain words.** Every change and every release passes through automatic scanners. They look for known
> vulnerabilities in the libraries Dhrithi uses, licences that are not allowed, leaked secrets, and anything
> suspicious in the files that would be published. If a scanner finds something, the change or release stops until
> the finding is fixed or a named owner accepts it in writing, with a reason and a date by which it must be looked
> at again. This page lists the scanners and how a finding is accepted.

## The gates

| Word | Meaning |
| --- | --- |
| advisory, CVE | A published report of a security problem in a specific version of a library. RustSec is the advisory database for Rust crates. |
| yanked crate | A Rust library version its authors withdrew. |
| locked | The exact versions recorded in the lock file (`Cargo.lock`, `uv.lock`), which are what a build actually uses. |
| wheel, sdist | The two kinds of files published to PyPI: a built package for one platform, and the source archive. |

| Gate | Runs | Blocks on |
| --- | --- | --- |
| `cargo deny` | `make verify`, CI | a licence outside the allow-list, a yanked crate, a wildcard version, a non-crates.io source, an advisory |
| `cargo audit` | `make audit`, CI | a RustSec advisory for a locked crate |
| `pip-audit` | CI | a known CVE in the locked Python dev environment |
| Trivy | `make trivy-scan`, CI, release | unfixed CRITICAL or HIGH findings |
| gitleaks | CI | a secret in the git history |
| `scripts/scan_dist.py` | `make scan`, release | secrets, vulnerable dependencies, bundled files without a licence, malicious-package heuristics in the wheel and sdist |

`make verify`, `make audit`, `make trivy-scan` and `make scan` run the gates locally. CI runs the gates marked CI
above, and the release workflow runs Trivy and the distribution scan before anything is published.

## Accepting a finding

Fix it if you can. If a finding is reviewed and accepted:

- **Distribution scan**: add it to `.scan-dist.toml` with a reason and, where the rule allows, the `paths` it is
  accepted at. Every entry has an owner and a `review_by` date; the scan blocks once the date has passed. The one
  accepted entry today is `capability-filesystem-read` in `dhrithi/cli.py`: the CLI reads the files a user names.
- **cargo deny**: change `deny.toml` with a comment naming the crate and why (for example, the LLVM exception
  licence of a PyO3 build dependency).
- **Trivy**: add the rule or CVE to `.trivyignore` with a comment.

These files, the scanners and the workflows are owned in `.github/CODEOWNERS`; changes need the owner's review.
