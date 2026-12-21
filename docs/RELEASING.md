# Releasing Nimbora-Community

## Preview 4.18.0

Use the [branch policy](BRANCHING.md) to merge the milestone into
`release/4.18.0`. After the post-merge checks pass, select **Actions →
Nimbora release → Run workflow**. Select **release/4.18.0** in the branch
picker and enter `v4.18.0`. A manual run is
always a preview. It does not require a tag, production secrets or approval.
It runs the release checks and exports the image without pushing it or
creating a GitHub release.

After the preview passes, promote `release/4.18.0` into `main` with a merge
commit. Verify checks on that commit before tagging it. After publication,
compare the Docker Hub digests of `4.18.0` and `latest` with the GitHub
release digest. Verify the four release assets and the Docker Hub overview
against `DOCKER.md` from the stable tag.

For a local check, [build the image](../README.md#test-4180-locally)
and [install Trivy](IMAGE-REPORTS.md#reproduce-locally), then run:

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.18.0
bash scripts/test_runtime_dependencies.sh
bash scripts/test_persistence.sh
for version in 4.17.0 4.18.0-alpha.2 4.18.0-beta.1 4.18.0-rc.1; do
  docker pull "liddletech/nimbora-community:$version"
  SEED_IMAGE="liddletech/nimbora-community:$version" SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
done
PATH="$PWD/target/tools:$PATH" bash scripts/scan_image.sh target/security-4180
python3 scripts/release_metadata.py v4.18.0 --dockerfile Dockerfile --report target/security-4180/trivy.json
```

For a trusted build, run the [Lambda invocation test](lambda-persistence.md#verify-a-restart)
with `bash scripts/test_lambda_persistence.sh`. This separate local test
mounts the Docker socket to start the Lambda runtime.

## Configure publishing before pushing a tag

1. Create [the GitHub environment](https://github.com/liddletech/nimbora-community/settings/environments)
   named `production`. Add at least one required reviewer and restrict
   deployment to tags matching `v*`. A solo maintainer who approves their
   own runs must allow self-review. Disable administrator bypass.
2. Add `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` as environment secrets.
   Use a Docker Hub identity with read and write access to
   `liddletech/nimbora-community`. The token does not need delete access.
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

For the initial rollout, copy the reviewed `DOCKER.md` into the repository
overview for [liddletech/nimbora-community](https://hub.docker.com/r/liddletech/nimbora-community).
After publication, verify the public overview, links and example image tag.
The archived upstream workflow targets another repository and must stay disabled.

## Publish a candidate

Only a new version tag pushed to `liddletech/nimbora-community` triggers
publication. Tag a reviewed commit on `main` or, for prereleases, the
matching `release/X.Y.Z` branch. The tag must match the Dockerfile
version. Update the workflow image name, preview default, local helper
defaults, changelog and build examples for each milestone.

| Tag | Docker Hub version | Runtime | Eligible for latest |
| --- | --- | --- | --- |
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

The release workflow runs lint, unit and helper tests, Kinesis TLS,
fresh persistence, encrypted upgrade and rollback, and Trivy. Any critical
finding or missing inventory blocks image transfer. The four reports
remain available even when the critical threshold fails.

Review the exact commit, image ID, findings and test results before
approving the pending deployment. Approve within three days while the
image artifact is available. The production job loads the tested archive,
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
   git switch -c feature/4.18.0-rc.1 origin/release/4.18.0
   ```

2. Open the milestone PR against `release/4.18.0`. Review CI and squash
   merge. Verify the merged commit passes the encrypted upgrade and
   rollback check before tagging it as a prerelease, such as
   `v4.18.0-rc.1`. Repeat for any additional release candidates.
3. Prepare stable metadata, release notes and the next Dependabot target on the final RC
   branch before its merge, or use the next numbered RC branch for
   final adjustments. Verify the exact stable build before promotion.
4. Open a PR from the release branch into `main`. Confirm that the
   runtime reports the stable version, that upgrade tests use the
   previous stable image and that the release checklist is complete.
   Merge with a merge commit to retain milestone ancestry.
5. Wait for CI on the merged commit, tag that commit with the stable
   version, and approve the verified production deployment. Confirm
   the published digest and release assets after completion.
6. Start the next release branch, verify the Dependabot targets and
   retire the old branch after verifying its tags.

For an urgent patch, branch from stable `main`, use a branch such as
`hotfix/4.18.1` and complete the same stable checks. Sync the released fix
back into the active release branch through a PR from `main`.
