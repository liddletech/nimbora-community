# Releasing Nimbora-Community

## Finish 4.16.0

Continue the existing development process on `main` through 4.16.0.
Keep the [branch policy](BRANCHING.md) advisory until the stable release.
The [roadmap](../ROADMAP.md) lists outstanding release work.

Review the [image reports](IMAGE-REPORTS.md) for each candidate.
For each milestone, align the Dockerfile build version, Docker workflow,
persistence and runtime dependency tests, scan script, changelog and build examples. Docker tags use
`4.16.0-alpha.4` and the Python package uses `4.16.0a4`. Use the same
stable version in both places at release time.

## Subsequent cycles

1. Start the active release branch from the latest stable commit.
   Create each milestone from the updated release branch. For example,
   after the release branch exists on GitHub, run the following locally.

   ```bash
   git fetch origin
   git switch -c feature/4.17.0-alpha.1 origin/release/4.17.0
   ```

2. Open the milestone PR against `release/4.17.0`. Review CI and squash
   merge. Verify the merged commit passes the encrypted upgrade and
   rollback check before tagging it as a prerelease, such as
   `v4.17.0-alpha.1`. Repeat for beta and RC milestones.
3. Prepare stable metadata, release notes and the next Dependabot target on the final RC
   branch before its merge, or use the next numbered RC branch for
   final adjustments. Verify the exact stable build before promotion.
4. Open a PR from the release branch into `main`. Confirm that the
   runtime reports the stable version, that upgrade tests use the
   previous stable image and that the release checklist is complete.
   Merge with a merge commit to retain milestone ancestry.
5. Wait for CI on the merged commit, tag that commit with the stable
   version, and publish the matching GitHub release and Docker image.
   Verify the published image before advancing `latest`. The current
   workflows only build and test. Publishing remains manual.
6. Start the next release branch, verify the Dependabot targets and
   retire the old branch after verifying its tags.

For an urgent patch, branch from stable `main`, use a branch such as
`hotfix/4.16.1` and complete the same stable checks. Sync the released fix
back into the active release branch through a PR from `main`.
