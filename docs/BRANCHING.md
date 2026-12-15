# Branching for Nimbora-Community

During 4.16.0 development, continue targeting `main`. The release policy
warns about future restrictions. After the [stable release](RELEASING.md),
keep `main` at the latest stable release and integrate each milestone on
one active release branch.

| Source example | Target | Purpose |
| --- | --- | --- |
| `feature/4.17.0-alpha.1` | `release/4.17.0` | First development milestone |
| `feature/4.17.0-beta.1` | `release/4.17.0` | Stabilization |
| `feature/4.17.0-rc.1` | `release/4.17.0` | Release candidate |
| `dependabot/...` | `release/4.17.0` | Routine dependency PRs from Dependabot |
| `release/4.17.0` | `main` | Stable promotion |
| `hotfix/4.16.1` | `main` | Urgent stable fix |
| `main` | `release/4.17.0` | Sync a stable fix into development |

Branch versions must match for milestone PRs. Milestone numbers start at 1.
Forks may submit milestone branches. Stable promotions, hotfixes, syncs and
Dependabot updates must originate in this repository. The policy checks
branch names and provenance. Maintainers review the version changes,
release contents and testing evidence before merging.

## First rollout after 4.16.0

1. During final release preparation, set `target-branch: "release/4.17.0"`
   in both entries in `.github/dependabot.yml`. Include this change in
   the stable commit so `main` stays at the stable tag. Keep `main` as
   the default branch.
2. Confirm the 4.16.0 stable tag and image. Create `release/4.17.0` from
   that commit before the next scheduled dependency update. Use a
   reviewed hotfix for urgent stable dependency fixes.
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
