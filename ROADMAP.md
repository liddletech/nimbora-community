# Nimbora-Community roadmap

## 4.20.0 — Infrastructure and automation persistence

Version 4.20.0 adds four services to the 16 in 4.19.0.
See the [support matrix](docs/persistence.md#persistence-support) for storage limits.
Linux AMD64 remains the supported platform. [Multi-architecture builds](#backlog) are deferred.
After publication, verify the release assets, Docker Hub overview and matching
`latest` digest before creating `release/4.21.0` from `v4.20.0` for Dependabot.

| Milestone | Deliverable | How to verify |
| --- | --- | --- |
| Alpha.1 | Separate [Docker Hub credentials](docs/RELEASING.md#docker-hub-overview) for image and overview publication. | Check that a missing overview token blocks updates without falling back to the image token. |
| Alpha.2 | EventBridge Scheduler groups, schedules, expressions, time zones, enabled state and target configuration. | Restore a disabled schedule and its SQS target reference. Verify updates and group deletion. Scope covers configuration only, with no replay of missed runs. |
| Alpha.3 | CloudWatch metric alarm definitions, thresholds, dimensions, action settings and SNS target references. | Restore a disabled action and verify it stays disabled. Test evaluation with fresh data and check for duplicate evaluators or notifications. |
| Alpha.4 | EC2 networking foundations including VPCs, subnets, security groups, rules and tags. | Preserve IDs, subnet associations and group references. Reconcile default resources without duplicates. Defer custom routes and gateways to Alpha.6. |
| Alpha.5 | CloudWatch composite alarms, alarm history and metric history, including timestamps, dimensions and units. | Compare historical queries and aggregates across restore. Recover child alarms before evaluating composite rules. Verify a new state transition without replaying old SNS notifications. |
| Alpha.6 | EC2 route tables, routes, subnet associations, internet gateways, NAT gateways and network ACLs. | Recover gateway attachments, NAT address and interface dependencies, route targets, ACL associations and ordered ingress and egress rules. Check main and default mappings and deletion of a restored network. |
| Alpha.7 | Kinesis Data Streams, shard topology, retained records, stream settings and tags. | Verify shard relationships after resharding. Use fresh iterators to read records in shard order with original sequence numbers and partition keys. Check retention, then append and read new records after recovery. |
| Beta.1 | Exercise all 20 services together and check CloudFormation stacks with restored resources. | Upgrade an encrypted 4.19.0 volume, roll back from a pre-upgrade backup and test stack updates and deletion. |
| RC.1 | Freeze scope and review security, compatibility and documentation. | Verify the service matrix, exclusions, upgrade instructions, image reports and hosted preview. |
| Stable | Promote the verified release branch to `main` with a merge commit. | Check release assets, matching version and `latest` digests, and the published Docker Hub overview. |

### Persistence acceptance criteria

For each new service, test container recreation, backup and restore, encrypted
snapshots, account and region isolation, and deletion followed by another
restart. Verify restored resources through their public APIs. Document any
unsupported dependencies before counting a service in the support matrix.

- Test consistent backups during writes to the CloudWatch SQLite database and
  Kinesis native store. Check abrupt restarts and reject incomplete restores.
  Document which files need volume encryption and test persistence disabled.
- Verify EC2 networking references across VPCs and subnets without requiring
  running instances. General instance and standalone interface persistence
  remain outside this release.
- Count CloudWatch and EC2 once each across their milestones. Kinesis Data
  Streams is separate from Firehose, which remains in the backlog.

## 4.19.0 — Build reliability, release automation and persistence

Develop on `release/4.19.0` from `v4.18.0`. Keep Linux AMD64 as the supported
platform for this cycle. Follow the [branching guide](docs/BRANCHING.md)
and [review documentation before each tag](docs/RELEASING.md#documentation-review-before-every-tag).

| Milestone | Deliverable | How to verify |
| --- | --- | --- |
| Alpha.1 | Improve build reliability, address security findings and automate the Docker Hub overview. | Run the checks below and preview the release without publishing. |
| Alpha.2 | Persist KMS keys, aliases, policies, tags, key state and rotation configuration. | Protect key material at rest. Verify that ciphertext created before restart or restore still decrypts, including through SSM and Secrets Manager. Test missing and incorrect persistence keys. |
| Alpha.3 | Persist Route 53 hosted zones and record sets, plus SES identities, templates and configuration sets. | Check restart, backup, restore and deletion for each resource. Verify DNS responses and template rendering after recovery. |
| Beta.1 | Test all 16 services together. | Exercise encrypted upgrade from 4.18.0, rollback from a pre-upgrade backup, mirror recovery, forced restarts and supported CloudFormation resource lifecycles. |
| RC.1 | Freeze features and review security, compatibility and documentation. | Run regression tests and the hosted preview. Check the service matrix, upgrade instructions, changelog and Docker Hub overview. |
| Stable | Prepare 4.19.0 metadata and promote the release branch to `main` with a merge commit. | Verify the published runtime, release assets, matching version and `latest` digests, and live Docker Hub overview. |

### Alpha.1 local checks

- [x] Simulate Maven rate limits and transient failures. Verify bounded retries,
  backoff, mirror fallback and checksum rejection. Exercise cold and cached
  builds and identify failed downloads in logs without exposing credentials.
- [x] Make the analytics test wait for the worker to process the session response.
  Test delayed responses including HTTP 403 and review similar asynchronous tests.
- [x] Compare the candidate and published 4.18.0 image with the same advisory
  database. Review the 104 high findings in the release report, starting with
  the 22 with listed fixes. Recheck npm, pip, Java and OS packages. Keep the
  zero-critical publication requirement.
- [x] Test publishing only the reviewed `DOCKER.md` from the approved stable tag to
  `liddletech/nimbora-community` after verifying `latest`. Read back the
  public overview and compare it with the tagged file. Test unchanged content,
  failed updates and safe retries without republishing the image. Verify that
  previews, prereleases and older release lines leave the overview unchanged.

### Alpha.2 verification

- [x] Add [encrypted KMS snapshots](docs/kms-persistence.md) with key state, rotation history, aliases, policies, grants and tags.
- [x] Test missing and incorrect keys, reject plaintext snapshots and check alias targets during strict verification.
- [x] Recover ciphertext stored in SSM and Secrets Manager after key rotation and mirror recovery.

### Alpha.3 verification

- [x] Persist [Route 53 and SES configuration](docs/dns-email-persistence.md) using the shared snapshot and backup framework.
- [x] Query the container resolver before the first Route 53 request and render an SES template after recreation.
- [x] Verify updates and deletions survive a subsequent restart.

### Beta.1 verification

- [x] Verify KMS key and alias references before modifying restored CloudFormation stacks. Test deletion with a changed alias target and retry after repair.
- [x] Exercise matching KMS aliases, SSM parameters and SES templates across two accounts and two regions.
- [x] Reject a damaged backup without creating the restore destination. Verify the intact backup can then be restored.
- [x] Add encrypted upgrade and rollback coverage for alpha.3 alongside 4.18.0 and the earlier alphas.

### RC.1 verification

- [x] Freeze service behavior and compare [image findings](docs/IMAGE-REPORTS.md#4190-rc1-security-review) with the published beta.1 image.
- [x] Review the 16-service support matrix, recovery examples and Docker Hub overview. Keep stable installation defaults on 4.18.0.
- [x] Include beta.1 in the encrypted upgrade and rollback workflow.
- [x] Verify the hosted release preview at the merged RC commit before tagging. The stable release was published from the verified merge commit.

### Stable promotion

Use `feature/4.19.0-rc.2` for the 4.19.0 build and documentation. Promote
`release/4.19.0` to `main` with a merge commit after verification. After
publication, verify `latest` and the overview, then branch `release/4.20.0`
from the stable tag for Dependabot.

## 4.18.0 — Security and persistence

Published [4.18.0](https://github.com/liddletech/nimbora-community/releases/tag/v4.18.0)
for Linux AMD64 with persistence for 13 services.

| Milestone | Deliverable |
| --- | --- |
| Alpha.1 | Review the 4.17.0 scan, update dependencies and verify security fixes against the published baseline. |
| Alpha.2 | Deliver [EventBridge, Step Functions and API Gateway persistence](docs/workflow-persistence.md) together. Verify restart, backup and restore for all three services. |
| Beta.1 | Test all 13 services together, including encrypted upgrades from 4.17.0 and alpha.2, cross-service delivery, recovery and rollback. |
| RC.1 | Freeze features, review documentation and run the release preview. |
| Stable | Promote to `main`, publish 4.18.0 and verify the image digest, release assets and Docker Hub overview. |

### Alpha.1 security follow-up

- [x] Compare the [local scans](docs/IMAGE-REPORTS.md#4180-alpha1-security-review) of the published 4.17.0 digest and the alpha.1 build.
- [x] Review the hosted alpha.1 scan and verify the release preview before tagging.
- [ ] Recheck npm and pip for compatible fixes to the remaining high findings.

## 4.17.0 — Persistence and release documentation

Target Linux AMD64. Keep `main` on the stable tag while developing on
`release/4.17.0`. Follow the [branch rollout](docs/BRANCHING.md) for
prereleases and stable promotion. Complete the [documentation review](docs/RELEASING.md#documentation-review-before-every-tag)
before each milestone tag.

| Proposed milestone | Deliverable |
| --- | --- |
| Alpha.1 | Verify branch protection, CI routing and Dependabot. Publish the [Docker Hub overview](DOCKER.md) for the current stable image. |
| Alpha.2 | Review high-severity dependencies, prioritize available fixes and rescan the AMD64 image. |
| Alpha.3 | Persist IAM users, roles, groups, policies and attachments. Define credential handling and encryption boundaries. |
| Alpha.4 | Persist Lambda functions, code and configuration. Verify IAM role references after restart. |
| Alpha.5 | Persist CloudWatch Logs groups, streams and events alongside CloudFormation stacks. Verify Lambda logging after restart and reconcile stack references to restored resources. |
| Beta.1 | Improve backup, restore and diagnostics. Exercise all ten services together and test upgrades from 4.16.0. |
| RC.1 | Freeze features, verify recovery and rollback, review documentation and run a release preview. |
| Stable | Promote the reviewed release, confirm image digest and assets, and verify the Docker Hub overview. |

### Alpha.2 security follow-up

- [x] Compare the published alpha.1 image with the local alpha.2 build.
  See [image reports](docs/IMAGE-REPORTS.md#4170-alpha2-dependency-changes).
- [x] Review the hosted beta.1 scan after the Guava update. Track the remaining
  tar and bundled setuptools findings in the [RC.1 scan](docs/IMAGE-REPORTS.md#4170-rc1-scan).

### 4.17.0 release candidate checks

- [x] Verify the [beta.1 release](https://github.com/liddletech/nimbora-community/releases/tag/v4.17.0-beta.1), image digest and four report assets.
- [x] Verify fresh recovery and encrypted upgrades from 4.16.0 and beta.1, including rollback.
- [x] Review post-merge CI and the [RC.1 preview](https://github.com/liddletech/nimbora-community/actions/runs/50370371746) before tagging.
- [x] Verify the published RC.1 digest and assets before stable promotion.

### Stable promotion

- [x] Verify the stable preview on `release/4.17.0` and merge into `main` with a merge commit.
- [x] Confirm CI on the merge commit before tagging. Verify the published image digest, `latest` and all four report assets.
- [x] Publish the reviewed [Docker Hub overview](DOCKER.md) and check the public page.
- [x] Create `release/4.18.0` from the stable tag for the next Dependabot cycle.

### CloudFormation persistence acceptance criteria

Beta.1 adds [strict backup checks](docs/persistence.md#strict-verification-in-4200) and verifies stack-managed log groups.
See [verification and recovery limits](docs/stack-and-log-persistence.md).

- [x] Define supported stack states and resource types. Preserve stack IDs, templates,
  parameters, tags, outputs, exports, events and logical-to-physical resource mappings.
- [x] Recreate the container with an SSM parameter and SQS queue managed by one stack.
  Verify the same stack and resource IDs, then update and delete the stack without
  duplicate or orphaned resources.
- [x] Test missing resources, interrupted operations and deleted stacks. Document
  recovery behavior for unsupported resources and prevent unintended re-execution.
- [x] Verify account and region isolation, persistence disabled, encryption, backups,
  restore and rollback. Keep sensitive parameters out of diagnostics and test redaction.

## 4.16.0 — Rebranding phase

[4.16.0](CHANGELOG.md#4160) targets Linux AMD64. See the
[release checklist](docs/RELEASING.md) for validation and publication.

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
- [x] Publish the RC.1 prerelease.
- [ ] Verify the published RC image digest and release assets.

### Before the stable release

- [ ] Review name and trademark availability, contributor terms and upstream notices.
- [ ] Audit bundled dependencies, redistribution terms and modified-file notices.
- [ ] Review remaining telemetry, update checks and external integrations.
- [x] Set the Compose default to 4.16.0.
- [ ] Confirm the stable image digest, release assets and `latest` after publication.

Preserve existing Python imports, the Compose service name, AWS endpoints,
port 4566, environment variables, volume paths and saved data.

## Backlog

### Multi-architecture support — future release

- [ ] Build native Linux ARM64 and AMD64 images with platform-specific runtime checksums.
- [ ] Run persistence and recovery tests, generate SBOMs and scan each platform.
- [ ] Verify the combined manifest and pulls of the versioned and `latest` tags on both architectures.
