# Nimbora-Community roadmap

## 4.16.0 — Rebranding phase

[4.15.0](CHANGELOG.md#4150) is the stable release on GitHub and Docker Hub.
[4.16.0-alpha.3](README.md#test-4160-alpha3-locally) is a local development build.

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

### Before the stable release

- [ ] Review name and trademark availability, contributor terms and upstream notices.
- [ ] Audit bundled dependencies, redistribution terms and modified-file notices.
- [ ] Review remaining telemetry, update checks and external integrations.
- [ ] Test multi-architecture images.
- [ ] Gate Docker Hub publishing on release checks and approval.
- [ ] Update Compose to the published 4.16.0 image after upgrade and rollback checks.

Preserve existing Python imports, the Compose service name, AWS endpoints,
port 4566, environment variables, volume paths and saved data.
