# Nimbora-Community roadmap

## 4.16.0 — Rebranding phase

[4.15.0](CHANGELOG.md#4150) is the stable release on GitHub and Docker Hub.
[4.16.0-rc.1](README.md#test-4160-rc1-locally) is the Linux AMD64 release
candidate. The feature freeze is in effect through 4.16.0.

### Alpha.1

- [x] Point installation and issue links to LiddleTech.
- [x] Replace upstream CI with fork-specific checks and test upgrades from 4.15.0.
- [x] Update Docker metadata, the Compose defaults and the startup banner.
- [x] Expose distribution details at `/_localstack/info` and disable event reporting by default.
- [x] Verify the new workflows on GitHub-hosted runners.

### Alpha.2

- [x] Add [branch policy](docs/BRANCHING.md) in advisory mode and disabled ruleset templates.
- [x] Run the five planned required checks on PRs to main and release branches.
- [ ] Verify alpha.2 checks on GitHub with a docs-only PR and a runtime PR.
- [ ] After 4.16.0 ships, activate the rulesets and start the first release branch.

### Alpha.3

- [x] Add [image reports](docs/IMAGE-REPORTS.md), SBOM generation and weekly dependency checks.
- [ ] Verify GitHub SARIF ingestion and review the initial findings.
- [ ] Agree on release thresholds and remediation priorities.

### Alpha.4

- [x] Refresh dependency pins and migrate local certificate generation.
- [x] Test the Kinesis Java client and Netty TLS in the Docker image.
- [x] Rescan the patched main image and compare with the alpha.3 baseline.
- [ ] Review remaining high-severity findings before stable release.

### Beta.1

- [x] Implement [tag-based publishing and manual previews](docs/RELEASING.md).
- [x] Require zero critical findings and deployment approval for publication.
- [x] Configure the production environment and verify a hosted preview.
- [x] Confirm the first prerelease image digest and GitHub assets.

### RC.1

- [x] Verify release candidate version handling and protect the stable image aliases.
- [x] Complete the full local unit suite and the stable upgrade and rollback checks.
- [x] Verify the encrypted upgrade and rollback from the published beta.1 image.
- [ ] Run the hosted RC.1 release preview.
- [ ] Verify the published RC image digest and release assets.

### Before the stable release

- [ ] Review name and trademark availability, contributor terms and upstream notices.
- [ ] Audit bundled dependencies, redistribution terms and modified-file notices.
- [ ] Review remaining telemetry, update checks and external integrations.
- [ ] Update Compose to the published 4.16.0 image after upgrade and rollback checks.

Preserve existing Python imports, the Compose service name, AWS endpoints,
port 4566, environment variables, volume paths and saved data.

## Backlog

- [ ] Evaluate Linux ARM64 support for a future release, including native
  builds, per-platform persistence tests, SBOMs, scans and manifest checks.
