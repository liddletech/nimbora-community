# Branching for Nimbora-Community

Keep `main` at the latest stable release and integrate each milestone on
one active release branch. The 4.22.0 branch starts at `v4.21.0`.
Confirm the stable image and release assets before publishing prereleases.

| Source example | Target | Purpose |
| --- | --- | --- |
| `feature/4.22.0-alpha.2` | `release/4.22.0` | Runtime Python security fixes |
| `feature/4.22.0-alpha.1` | `release/4.22.0` | Security baseline and release tracking |
| `feature/4.21.0-alpha.1` | `release/4.21.0` | Parallel verification |
| `feature/4.21.0-alpha.2` | `release/4.21.0` | Dependency remediation |
| `feature/4.21.0-alpha.3` | `release/4.21.0` | Firehose persistence |
| `feature/4.21.0-alpha.4` | `release/4.21.0` | Route 53 Resolver persistence |
| `feature/4.21.0-alpha.5` | `release/4.21.0` | Encrypted ACM persistence |
| `feature/4.21.0-alpha.6` | `release/4.21.0` | Lambda SQS mapping persistence |
| `feature/4.21.0-alpha.7` | `release/4.21.0` | DynamoDB Streams persistence |
| `feature/4.21.0-alpha.8` | `release/4.21.0` | AWS Config persistence |
| `feature/4.21.0-beta.4` | `release/4.21.0` | Alpha.9 ECR persistence (Alpha.9 branch used for CI) |
| `feature/4.21.0-alpha.9` | `release/4.21.0` | Phase 2A CI maintenance |
| `feature/4.21.0-alpha.10` | `release/4.21.0` | Cloud Map HTTP service discovery and persistence |
| `feature/4.21.0-alpha.11` | `release/4.21.0` | AppConfig hosted configuration and persistence |
| `feature/4.21.0-alpha.12` | `release/4.21.0` | Service Quotas and persistent local overrides |
| `feature/4.21.0-beta.1` | `release/4.21.0` | Stabilization |
| `feature/4.21.0-beta.2` | `release/4.21.0` | CI performance and upgrade policy maintenance |
| `feature/4.21.0-beta.3` | `release/4.21.0` | Phase 2C artifact reuse maintenance, no new image tag |
| `feature/4.21.0-beta.5` | `release/4.21.0` | Beta.2 parallel recovery checks and security review |
| `feature/4.21.0-rc.1` | `release/4.21.0` | Release candidate |
| `feature/4.21.0-rc.2` | `release/4.21.0` | Stable preparation |
| `dependabot/...` | `release/4.22.0` | Routine dependency PRs from Dependabot |
| `release/4.21.0` | `main` | Stable promotion |
| `hotfix/4.21.1` | `main` | Urgent stable fix |
| `main` | `release/4.22.0` | Sync a stable fix into development |

Branch versions must match for milestone PRs. Milestone numbers start at 1.
Forks may submit milestone branches. Stable promotions, hotfixes, syncs and
Dependabot updates must originate in this repository. The policy checks
branch names and provenance. Maintainers review the version changes,
release contents and testing evidence before merging.

CI and Docker jobs run when a PR opens, receives a push, reopens or becomes
ready for review. Title and description edits still run the lightweight policy
and CODEOWNERS checks. If the base branch changes, close and reopen the PR
to verify the new target before merging.

## Stable handoff

Both Dependabot entries target `release/4.22.0`. This branch was created from the verified stable `v4.21.0` commit. See the [roadmap](../ROADMAP.md) for all milestones. Keep `main`
as the default branch. Follow the [promotion checklist](RELEASING.md#4210-promotion-checklist)
once the release candidate has passed verification.

## First rollout after 4.16.0

1. Publish `release/4.17.0` from `v4.16.0` and open the alpha.1 PR
   against it. Keep `main` as the default branch.
2. Both version-update entries in the alpha.1 Dependabot config target
   `release/4.17.0`. The default branch still holds the 4.16.0 config.
   Until a reviewed stable change carries the configuration to `main`,
   review routine updates on a milestone branch and close superseded PRs.
   For urgent security fixes, use a reviewed hotfix from `main` and sync it
   into development. Security updates continue to target the default branch.
   See [Dependabot configuration](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference#target-branch).
3. Verify a docs-only PR and a runtime PR. Check that `unit`, `lint`,
   `persistence`, `validate-codeowners` and `release-policy` all appear.
   The path-filtered `script-tests` check stays optional.
4. In Settings → Secrets and variables → Actions → Variables, set the
   repository variable `ENFORCE_RELEASE_POLICY` to `true`. Rerun the policy
   on a valid milestone PR and a temporary feature PR targeting `main`.
   Confirm the latter fails and close it without merging.
5. Create the two disabled rulesets below once. Review them in Settings →
   Rules → Rulesets and activate them after the checks above pass. Existing
   rulesets should be updated in place.

```bash
gh api --method POST repos/liddletech/nimbora-community/rulesets --input .github/rulesets/release.json
gh api --method POST repos/liddletech/nimbora-community/rulesets --input .github/rulesets/main.json
```

The [ruleset templates](../.github/rulesets) require current branches, resolved
review threads and PRs with zero mandatory approvals for a solo maintainer.
They block force pushes. Only `main` blocks deletion. GitHub settings are
separate from the checked-in files. See the [GitHub rulesets API](https://docs.github.com/en/rest/repos/rules).

To pause routing enforcement, set the variable to `false` and rerun the
affected check. This leaves the other required checks in place.
