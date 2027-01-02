# Releasing Nimbora-Community

## Preview 4.22.0-alpha.2

After the post-merge workflows pass, select **Actions → Nimbora release →
Run workflow** on `release/4.22.0` and enter `v4.22.0-alpha.2`.
A manual preview verifies without publishing. Tag only the verified release
branch commit. Confirm that `latest` and the overview stay on 4.21.0.

For a local check, [build the image](../README.md#test-4220-alpha2-locally)
and [install Trivy](IMAGE-REPORTS.md#reproduce-locally).

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.22.0-alpha.2
bash scripts/test_recovery.sh
docker pull liddletech/nimbora-community:4.20.0
SEED_IMAGE=liddletech/nimbora-community:4.20.0 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.21.0
SEED_IMAGE=liddletech/nimbora-community:4.21.0 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
export PATH="$PWD/target/tools:$PATH"
bash scripts/verify_security_baseline.sh
docker pull liddletech/nimbora-community:4.22.0-alpha.1
SEED_IMAGE=liddletech/nimbora-community:4.22.0-alpha.1 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
TRIVY_SKIP_DB_UPDATE=true TRIVY_SKIP_JAVA_DB_UPDATE=true bash scripts/scan_image.sh target/security-4220-a2
python3 scripts/release_metadata.py v4.22.0-alpha.2 --dockerfile Dockerfile --report target/security-4220-a2/trivy.json
```

See [release checks](CONTRIBUTING.md#release-checks) for the trusted Lambda
test and [compare the scans](IMAGE-REPORTS.md#compare-two-image-scans).

### Trusted artifact reuse

The release workflow first looks up the latest CI and Docker **push** runs for
the exact commit in `liddletech/nimbora-community`. Prereleases use the matching
`release/X.Y.Z` branch and stable releases use `main`. Both runs must have started
less than 24 hours ago and completed successfully. The Docker run must be on
its first attempt so a partial retry cannot mix artifacts. Pull requests,
scheduled runs and manual previews cannot supply artifacts.

The lookup verifies lint, unit tests, build, recovery, scan, every required
upgrade and the persistence gate. It checks the two archive digests against
GitHub, validates the version, commit, package inventory, critical count,
SBOM and SARIF, then loads the image and compares its ID with the scan.
The run summary identifies the source runs. A hit skips duplicate CI and
image jobs. Helper tests, tag eligibility and deployment approval still apply.

If the lookup fails or times out, the workflow runs full CI and image
verification. Set `force_full` on a manual dispatch to exercise that path
or obtain a new scan. This setting affects only that preview. The tag run
independently checks for eligible branch artifacts. A preview never publishes.

After approval, publication rechecks the pinned run IDs, artifact IDs and
digests, expiration and report identity. If evidence has changed or expired,
publication stops before Docker Hub login. Rerun **all jobs** on the same tag
to select a fresh verification path and obtain a new approval. Never move the
tag to recover from an expired artifact.

For the Phase 2C maintenance PR, compare normal and forced previews of the
same merged SHA after the push checks pass. Expect the same helper checks,
a verified image ID in each summary, and no deployment. No tag is needed.
Each checkout has a five-minute timeout.

### Parallel verification

The build exports one `release-image` artifact. Recovery, scan and upgrade workers
verify its Docker image ID before use. Each matrix job tests one published source.
The build runs `python3 scripts/upgrade_policy.py 4.22.0-alpha.2` with the
candidate version to select up to three concurrent sources from the changelog.
Check the [upgrade policy](UPGRADE-POLICY.md) and confirm that all selected
Docker tags exist before the preview. Mark unpublished past entries as development
milestones and keep release headings in the form `## X.Y.Z` or `## X.Y.Z-rc.N`.
A failed source leaves the others running for diagnostics.
The required `persistence` job checks all results. Only PRs into release branches
skip the upgrade matrix. Retry failed jobs while artifacts are available (three days
for release workflows, one day otherwise). After expiry rerun the full workflow.

The recovery job runs `bash scripts/test_recovery.sh`. The full persistence
test runs alongside a sequence of runtime, disabled persistence and DynamoDB
Streams checks. Each test has its own containers and temporary storage.
The job waits for both groups and reports each duration and exit code.
Rerun an individual failure locally with `bash scripts/test_<name>.sh`.

### Beta.2 timing comparison

These completed Docker push runs include the persistence gate and exclude
queue time before the first job started. The combined time sums job durations.

| Run | Elapsed | Combined runner time | Recovery | Three upgrades |
| --- | ---: | ---: | ---: | ---: |
| [Alpha.12](https://github.com/liddletech/nimbora-community/actions/runs/52638340485) | 6m 29s | 19m 01s | 4m 01s | 4m 04s |
| [Beta.1](https://github.com/liddletech/nimbora-community/actions/runs/52875315950) | 7m 56s | 21m 14s | 5m 18s | 4m 44s |
| [Beta.2](https://github.com/liddletech/nimbora-community/actions/runs/52891638596) | 6m 26s | 17m 18s | 2m 54s | 4m 06s |
| [RC.1](https://github.com/liddletech/nimbora-community/actions/runs/53145112117) | 6m 00s | 17m 08s | 2m 55s | 3m 50s |

Beta.2 ran recovery checks concurrently. Compared with Beta.1, recovery
finished 2m 24s earlier and the full workflow finished 1m 30s earlier.
The longest upgrade took 4m 01s. These are single runs with different
prerelease sources and runner loads.

The `persistence` job summary lists the elapsed span and combined runner time
of completed jobs in the current attempt. The upgrade span includes gaps
between workers. The report excludes initial queue time, jobs still running
and later release steps. Reporting errors leave the required check result intact.

Compare three full previews with the [Alpha.8 baseline](../ROADMAP.md#phase-2-verification-plan).
Use the same commit and upgrade list for all three runs. Dispatch one preview
at a time on the release branch. For CI maintenance, keep the current
image version and do not create another tag.
Measure dispatch through the end of `verify`, including queues. Record runner minutes
and artifact transfer overhead separately. The median target is under 15 minutes.
PRs consume existing cache entries. Only branch builds export layers and scheduled
builds refresh them. Keep tag publication subject to production approval.

For a successful first-attempt preview, use the GitHub CLI and jq to measure
elapsed seconds and total active job seconds through verification. The
[4.20.0 main preview](https://github.com/liddletech/nimbora-community/actions/runs/51964606779)
took 2,257 elapsed seconds and 2,715 runner seconds. Replace the run ID to
compare a new preview. Runner seconds here exclude billing rounding.

```bash
RUN_ID=51964606779
run="repos/liddletech/nimbora-community/actions/runs/$RUN_ID"
start=$(gh api "$run" --jq .created_at)
gh api "$run/jobs?per_page=100" | jq -e --arg start "$start" '
  [.jobs[] | select(.conclusion == "success")] as $jobs
  | ($jobs[] | select(.name == "verify") | .completed_at) as $finish
  | {
      verification_seconds: (($finish | fromdateiso8601) - ($start | fromdateiso8601)),
      runner_seconds: ([$jobs[] | select(.completed_at <= $finish)
        | (.completed_at | fromdateiso8601) - (.started_at | fromdateiso8601)] | add)
    }'
```

## 4.21.0 promotion checklist

- [x] Review the [service matrix](persistence.md#new-in-4210), [recovery instructions](persistence.md#test-upgrades-rollback-and-crash-recovery), [local security comparison](IMAGE-REPORTS.md#4210-security-review) and [CI timings](#beta2-timing-comparison).
- [x] Verified the [RC.1 release assets](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0-rc.1) and image digest. At RC.1 publication, `latest` still pointed to 4.20.0.
- [x] Update stable defaults, release notes, Docker Hub overview and next Dependabot target.
- [x] Verified local encrypted upgrades and rollback from 4.19.0, 4.20.0 and 4.21.0-rc.1.
- [x] Verified the stable preview, [merged into main](https://github.com/liddletech/nimbora-community/pull/58) and repeated verification.
- [x] Verified the [stable release](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0), assets, matching stable and `latest` digests and the live overview.

## Configure publishing before pushing a tag

1. Create [the GitHub environment](https://github.com/liddletech/nimbora-community/settings/environments)
   named `production`. Add at least one required reviewer and restrict
   deployment to tags matching `v*`. A solo maintainer who approves their
   own runs must allow self-review. Disable administrator bypass.
2. Configure three environment secrets in `production` for releases starting with 4.20.0.
   - `DOCKERHUB_USERNAME` identifies the Docker Hub account for both jobs.
   - `DOCKERHUB_TOKEN` needs Read & Write for image publication.
   - `DOCKERHUB_OVERVIEW_TOKEN` is a separate Read, Write & Delete token for
     editing the repository description. Only the overview step receives it.
     During 4.19.0 publication, Read & Write alone returned HTTP 403 on PATCH.

   Create the overview token first, then reduce the image token to Read & Write.
   Re-running the original 4.19.0 workflow still uses the shared token.
   GitHub release creation uses the job's built-in token.
3. Review the preview and the [image reports](IMAGE-REPORTS.md). Confirm
   that the image architecture is Linux AMD64. Multi-architecture
   publishing is in the [backlog](../ROADMAP.md#backlog).

## Documentation review before every tag

The unit suite compares candidate image references, the preview heading,
the newest changelog entry and the Docker Hub image name. Review the
content and examples manually as well.

For each alpha, beta, RC, stable release and patch, complete this checklist
in the release PR before tagging. Record the reviewed commit and test results.
If a document needs no change, mark it reviewed. Resolve outdated instructions
before proceeding.

- [ ] Review the README, changelog, roadmap, release notes and known limitations.
  Distinguish shipped features from planned work.
- [ ] Review all service guides, persistence support tables, configuration,
  backup, restore, upgrade, rollback and troubleshooting instructions. Include
  contributor, branching, security report and release instructions in the review.
- [ ] Check version references against the Dockerfile, Compose defaults,
  `.env.example`, workflow inputs and helper scripts. Keep stable installation
  examples on the published stable image during prerelease development.
- [ ] Check links and run changed examples with disposable volumes. Confirm the
  documented runtime version and persistence behavior.
- [ ] Review [DOCKER.md](../DOCKER.md) against the stable image. Preview its
  Markdown and verify that links work outside GitHub. Prepare any stable update
  before tagging and publish it when the corresponding image is available.

### Docker Hub overview

For the newest stable tag at the tip of `main`, the publishing job verifies
`latest` and passes the digest to a separate `overview` job. Approve that
production job if prompted. It checks the tag and branch again and requires
both public Docker Hub digests to match. It reads `DOCKER.md` directly from
the release commit and updates only the repository's full description.
An identical public description skips login and publication.

If the overview fails, check the Docker Hub token permissions and the two
public tags. Retry only the failed overview job while the commit remains
current. A retry verifies the public content even if the previous write
succeeded. Keep the archived upstream workflow disabled.

## Publish a candidate

Only a new version tag pushed to `liddletech/nimbora-community` triggers
publication. Tag a reviewed commit on `main` or, for prereleases, the
matching `release/X.Y.Z` branch. The tag must match the Dockerfile
version. Update the workflow image name, preview default, local helper
defaults, changelog and build examples for each milestone.

| Tag | Docker Hub version | Runtime | Eligible for latest |
| --- | --- | --- | --- |
| `v4.22.0-alpha.2` | `4.22.0-alpha.2` | `4.22.0a2` | No |
| `v4.22.0-alpha.1` | `4.22.0-alpha.1` | `4.22.0a1` | No |
| `v4.21.0` | `4.21.0` | `4.21.0` | Yes |
| `v4.21.0-rc.1` | `4.21.0-rc.1` | `4.21.0rc1` | No |
| `v4.21.0-beta.2` | `4.21.0-beta.2` | `4.21.0b2` | No |
| `v4.21.0-beta.1` | `4.21.0-beta.1` | `4.21.0b1` | No |
| `v4.21.0-alpha.12` | `4.21.0-alpha.12` | `4.21.0a12` | No |
| `v4.21.0-alpha.11` | `4.21.0-alpha.11` | `4.21.0a11` | No |
| `v4.21.0-alpha.10` | `4.21.0-alpha.10` | `4.21.0a10` | No |
| `v4.21.0-alpha.9` | `4.21.0-alpha.9` | `4.21.0a9` | No |
| `v4.21.0-alpha.8` | `4.21.0-alpha.8` | `4.21.0a8` | No |
| `v4.21.0-alpha.7` | `4.21.0-alpha.7` | `4.21.0a7` | No |
| `v4.21.0-alpha.6` | `4.21.0-alpha.6` | `4.21.0a6` | No |
| `v4.21.0-alpha.5` | `4.21.0-alpha.5` | `4.21.0a5` | No |
| `v4.21.0-alpha.4` | `4.21.0-alpha.4` | `4.21.0a4` | No |
| `v4.21.0-alpha.3` | `4.21.0-alpha.3` | `4.21.0a3` | No |
| `v4.21.0-alpha.2` | `4.21.0-alpha.2` | `4.21.0a2` | No |
| `v4.21.0-alpha.1` | `4.21.0-alpha.1` | `4.21.0a1` | No |
| `v4.20.0` | `4.20.0` | `4.20.0` | Yes |
| `v4.20.0-rc.1` | `4.20.0-rc.1` | `4.20.0rc1` | No |
| `v4.20.0-beta.1` | `4.20.0-beta.1` | `4.20.0b1` | No |
| `v4.20.0-alpha.7` | `4.20.0-alpha.7` | `4.20.0a7` | No |
| `v4.20.0-alpha.6` | `4.20.0-alpha.6` | `4.20.0a6` | No |
| `v4.20.0-alpha.5` | `4.20.0-alpha.5` | `4.20.0a5` | No |
| `v4.20.0-alpha.4` | `4.20.0-alpha.4` | `4.20.0a4` | No |
| `v4.20.0-alpha.3` | `4.20.0-alpha.3` | `4.20.0a3` | No |
| `v4.20.0-alpha.2` | `4.20.0-alpha.2` | `4.20.0a2` | No |
| `v4.20.0-alpha.1` | `4.20.0-alpha.1` | `4.20.0a1` | No |
| `v4.19.0-alpha.1` | `4.19.0-alpha.1` | `4.19.0a1` | No |
| `v4.19.0-alpha.2` | `4.19.0-alpha.2` | `4.19.0a2` | No |
| `v4.19.0-alpha.3` | `4.19.0-alpha.3` | `4.19.0a3` | No |
| `v4.19.0-beta.1` | `4.19.0-beta.1` | `4.19.0b1` | No |
| `v4.19.0-rc.1` | `4.19.0-rc.1` | `4.19.0rc1` | No |
| `v4.19.0` | `4.19.0` | `4.19.0` | Yes |
| `v4.18.0` | `4.18.0` | `4.18.0` | Yes |
| `v4.18.0-rc.1` | `4.18.0-rc.1` | `4.18.0rc1` | No |
| `v4.18.0-beta.1` | `4.18.0-beta.1` | `4.18.0b1` | No |
| `v4.18.0-alpha.2` | `4.18.0-alpha.2` | `4.18.0a2` | No |
| `v4.18.0-alpha.1` | `4.18.0-alpha.1` | `4.18.0a1` | No |
| `v4.17.0` | `4.17.0` | `4.17.0` | Yes |
| `v4.17.0-rc.1` | `4.17.0-rc.1` | `4.17.0rc1` | No |
| `v4.17.0-beta.1` | `4.17.0-beta.1` | `4.17.0b1` | No |
| `v4.17.0-alpha.5` | `4.17.0-alpha.5` | `4.17.0a5` | No |
| `v4.17.0-alpha.4` | `4.17.0-alpha.4` | `4.17.0a4` | No |
| `v4.17.0-alpha.3` | `4.17.0-alpha.3` | `4.17.0a3` | No |
| `v4.17.0-alpha.2` | `4.17.0-alpha.2` | `4.17.0a2` | No |
| `v4.17.0-alpha.1` | `4.17.0-alpha.1` | `4.17.0a1` | No |
| `v4.16.0-alpha.4` | `4.16.0-alpha.4` | `4.16.0a4` | No |
| `v4.16.0-beta.1` | `4.16.0-beta.1` | `4.16.0b1` | No |
| `v4.16.0-rc.1` | `4.16.0-rc.1` | `4.16.0rc1` | No |
| `v4.16.0` | `4.16.0` | `4.16.0` | Yes |

The release workflow requires lint, unit and helper tests, Kinesis TLS,
fresh persistence, encrypted upgrade and rollback, and Trivy. Any critical
finding or missing inventory blocks publication. The four public reports
remain available even when the critical threshold fails.

Review the exact commit, image ID, findings and test results before
approving the pending deployment. Reused evidence expires 24 hours after
the source runs started. Fresh release builds retain images for three days. The production job loads the tested archive,
checks the image ID, pushes the version, pulls it back and compares the ID.
It creates a GitHub release with generated notes, the image digest,
CycloneDX SBOM, package inventory, SARIF and scan summary. Only the highest
stable version tag at the current `main` tip may advance GitHub and Docker
Hub `latest`. The publisher pulls `latest` back from Docker Hub and fails if
the image ID differs from the tested build. At this point the GitHub release
and versioned image already exist. Check both tags before retrying a failed
alias update. Prereleases always use a version tag only.

To refresh a cached tag, run `docker pull liddletech/nimbora-community:latest`.
Existing containers keep their original image until recreated.

## Interrupted runs

- If setup is missing, configure the environment and rerun failed jobs.
- If the Docker version exists, a retry can reuse it only when its image
  ID matches the tested artifact. Stop and investigate a mismatch.
- If GitHub release creation already succeeded, inspect the published
  assets and registry digest before repairing any missing alias. The
  workflow does not overwrite an existing GitHub release.
- For an expired archive or code correction, prepare a new candidate.
  Keep previously published tags intact.

## Subsequent cycles

1. Start the active release branch from the latest stable commit.
   Create each milestone from the updated release branch. For example,
   after the release branch exists on GitHub, run the following locally.

   ```bash
   git fetch origin
   git switch -c feature/4.22.0-alpha.2 origin/release/4.22.0
   ```

2. Open the milestone PR against `release/4.22.0`. Review CI and squash
   merge. Verify the merged commit passes the encrypted upgrade and
   rollback check before tagging it as a prerelease, such as
   `v4.22.0-alpha.2`. Repeat for any additional release candidates.
3. Prepare stable metadata, release notes and the next Dependabot target on the final RC
   branch before its merge, or use the next numbered RC branch for
   final adjustments. Verify the exact stable build before promotion.
4. Open a PR from the release branch into `main`. Confirm that the
   runtime reports the stable version, that upgrade tests use the
   two preceding stable minor releases and the latest RC, and that the release checklist is complete.
   Merge with a merge commit to retain milestone ancestry.
5. Wait for CI on the merged commit, tag that commit with the stable
   version, and approve the verified production deployment. Confirm
   the published digest and release assets after completion.
6. Start the next release branch, verify the Dependabot targets and
   retire the old branch after verifying its tags.

For an urgent patch, branch from stable `main`, use a branch such as
`hotfix/4.21.1` and complete the same stable checks. Sync the released fix
back into the active release branch through a PR from `main`.
