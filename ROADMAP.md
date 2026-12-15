# Nimbora-Community roadmap

## 4.16.0 — Rebranding phase

[4.15.0](CHANGELOG.md#4150) is the stable release on GitHub and Docker Hub.
[4.16.0-alpha.1](README.md#test-4160-alpha1-locally) is a local development build.

### Alpha.1

- [x] Point installation and issue links to LiddleTech.
- [x] Replace upstream CI with fork-specific checks and test upgrades from 4.15.0.
- [x] Update Docker metadata, the Compose defaults and the startup banner.
- [x] Expose distribution details at `/_localstack/info` and disable event reporting by default.
- [ ] Verify the new workflows on GitHub-hosted runners.

### Before the stable release

- [ ] Review name and trademark availability, contributor terms and upstream notices.
- [ ] Audit bundled dependencies, redistribution terms and modified-file notices.
- [ ] Review remaining telemetry, update checks and external integrations.
- [ ] Add image scanning, a software bill of materials and multi-architecture tests.
- [ ] Gate Docker Hub publishing on release checks and approval.
- [ ] Update Compose to the published 4.16.0 image after upgrade and rollback checks.

Preserve existing Python imports, the Compose service name, AWS endpoints,
port 4566, environment variables, volume paths and saved data.
