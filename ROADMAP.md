# Nimbora-Community roadmap

## Next release — Rebranding Phase

[4.15.0](CHANGELOG.md#4150) delivers persistence under the Nimbora-Community
name with a locally built image. The next release will focus on distribution
and project identity. Its version and publication date are still open.

- [ ] Review name and trademark availability before public distribution.
- [ ] Audit bundled dependencies, redistribution terms, license copies,
      modified-file notices and upstream attribution.
- [ ] Review upstream telemetry, update checks and external integrations.
- [ ] Update Dockerfile metadata and Compose image and container defaults.
- [ ] Update the startup banner and expose distribution metadata while
      preserving the existing health and information endpoints.
- [ ] Coordinate the GitHub repository rename and update links, workflows
      and release automation.
- [ ] Set up a container registry, publish verified images and document
      installation and upgrades from the locally built 4.15.0 image.

Keep existing Python imports, the Compose service name, AWS endpoints,
port 4566, environment variables, volume paths and saved data compatible.
Test upgrade and rollback from 4.15.0 before changing distribution defaults.
