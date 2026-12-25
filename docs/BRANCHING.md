# Branching for Nimbora-Community

Keep `main` at the latest stable release and integrate each milestone on
one active release branch. The 4.20.0 branch starts at `v4.19.0`.
Confirm the stable image and release assets before publishing prereleases.

| Source example | Target | Purpose |
| --- | --- | --- |
| `feature/4.20.0-alpha.1` | `release/4.20.0` | Docker Hub credential separation |
| `feature/4.20.0-alpha.2` | `release/4.20.0` | EventBridge Scheduler |
| `feature/4.20.0-alpha.3` | `release/4.20.0` | CloudWatch metric alarms |
| `feature/4.20.0-alpha.4` | `release/4.20.0` | EC2 networking foundations |
| `feature/4.20.0-alpha.5` | `release/4.20.0` | CloudWatch composite alarms, alarm history and metric history |
| `feature/4.20.0-alpha.6` | `release/4.20.0` | Advanced EC2 networking |
| `feature/4.20.0-alpha.7` | `release/4.20.0` | Kinesis Data Streams |
| `feature/4.20.0-beta.1` | `release/4.20.0` | Stabilization |
| `feature/4.20.0-rc.1` | `release/4.20.0` | Release candidate |
| `feature/4.20.0-rc.2` | `release/4.20.0` | Stable metadata and final verification |
| `dependabot/...` | `release/4.20.0` | Routine dependency PRs from Dependabot |
| `release/4.20.0` | `main` | Stable promotion |
| `hotfix/4.20.1` | `main` | Urgent stable fix |
| `main` | `release/4.20.0` | Sync a stable fix into development |

Branch versions must match for milestone PRs. Milestone numbers start at 1.
Forks may submit milestone branches. Stable promotions, hotfixes, syncs and
Dependabot updates must originate in this repository. The policy checks
branch names and provenance. Maintainers review the version changes,
release contents and testing evidence before merging.

## Stable handoff

The stable preparation PR moves both Dependabot targets to `release/4.21.0`.
Create that branch from `v4.20.0` after verifying publication. Keep `main`
as the default branch. Follow the [promotion checklist](RELEASING.md#4200-promotion-checklist)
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
