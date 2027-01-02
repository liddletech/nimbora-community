# Nimbora-Community changelog

This fork builds on [LocalStack Community](https://github.com/localstack/localstack).
Entries describe changes in this repository. See the [upgrade guide](docs/persistence.md#build-and-upgrade)
before opening an existing volume with a newer image.

## 4.22.0-alpha.2

- Use docutils 0.23.2 with both AWS CLI installations and refresh pip’s bundled pkg_resources from setuptools 78.1.1 in the Docker image.
- Test CLI help rendering and offline wheel installation in both Python environments. See the [image build notes](docs/IMAGE-REPORTS.md#4220-alpha2-runtime-wheels).

## 4.22.0-alpha.1

- Reproduce the [4.21.0 security baseline](docs/IMAGE-REPORTS.md#reproduce-the-4210-baseline) from the published image digest and checksum-verified SARIF report.
- Map 74 high-severity occurrences to 13 [remediation issues](ROADMAP.md#4210-security-inventory) and record advisory changes separately. This milestone establishes the baseline for future fixes.
- Test encrypted upgrades and rollback from 4.20.0 and 4.21.0.

## 4.21.0

Persistence now covers [29 services](docs/persistence.md#persistence-support).
The nine additions are Firehose, Route 53 Resolver DNS Firewall, Certificate
Manager, DynamoDB Streams, AWS Config, private ECR, Cloud Map, AppConfig and
Service Quotas. See the [support matrix](docs/persistence.md#new-in-4210)
for supported operations and limitations. Lambda also restores SQS event
source mappings.

### Before upgrading

- Follow the [upgrade guide](docs/persistence.md#build-and-upgrade) from 4.19.0 or 4.20.0. Keep the original volume, image and snapshot key for rollback.
- [Export existing Config definitions](docs/config-persistence.md#upgrades-and-backups) and [check DynamoDB Streams mappings](docs/dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7) before shutdown.
- Enable snapshot encryption to persist ACM certificates and KMS keys. Use encrypted storage for data outside the JSON snapshots.
- Review initialization scripts that depend on npm, npx, Git or GnuPG. These build tools are no longer in the runtime image.

### Release checks

Recovery tests run in parallel with runtime and Streams checks. The required
upgrade matrix covers two prior stable series and the preceding prerelease.
See [CI timings](docs/RELEASING.md#beta2-timing-comparison) and the
[security review](docs/IMAGE-REPORTS.md).

## 4.21.0-rc.1

- Freeze the [29-service persistence scope](docs/persistence.md#new-in-4210) and document migration limits before stable promotion.
- Verify encrypted upgrades and rollback from 4.19.0, 4.20.0 and 4.21.0-beta.2 under the [upgrade policy](docs/UPGRADE-POLICY.md).
- Record [CI timings](docs/RELEASING.md#beta2-timing-comparison) and review the [image reports](docs/IMAGE-REPORTS.md).

## 4.21.0-beta.2

- Run 29-service recovery alongside the runtime, disabled persistence and DynamoDB Streams checks. Report individual durations and require all four results.
- Wait for Kinesis streams to become active before changing retention or writing records in recovery tests.
- List high-severity findings with available fixes in the image report, grouped by package, version and advisory.

## 4.21.0-beta.1

- Exercise recovery across all 29 services. Send a fresh message through a restored CloudFormation queue export, forward it through Firehose and verify the S3 contents after restart.
- Check that a restored Lambda mapping delivers from a stack-managed queue to the published alias in the trusted local runtime test.

## 4.21.0-alpha.12

- Add [Service Quotas](docs/servicequotas-persistence.md) default and applied quota reads, with regional local overrides and reset. Persistence now covers 29 services. Overrides do not change limits enforced by other services.

## 4.21.0-alpha.11

- Add [AWS AppConfig](docs/appconfig-persistence.md) hosted freeform profiles, versioned content, application and environment management, tags and immediate deployments. Fresh AppConfig Data sessions serve the deployed version after recovery. Persistence now covers 28 services.

## 4.21.0-alpha.10

- Add [AWS Cloud Map](docs/servicediscovery-persistence.md) HTTP namespaces, services, instance discovery, custom health and tags. Persistence now covers 27 services. DNS namespaces and automatic registration remain out of scope.

## 4.21.0-alpha.9

- Add [private ECR](docs/ecr-persistence.md) repositories, tags, policies and image manifests with encrypted snapshot support. This brings persistence coverage to 26 services.
- Create real local repositories for new CloudFormation stacks. Earlier placeholder repositories are not migrated. Docker registry operations remain unsupported.

## 4.21.0-alpha.8

- Restore [AWS Config](docs/config-persistence.md) recorder definitions, recording status and timestamps, delivery channels, rules and rule tags. This brings persistence coverage to 25 services.
- Validate Config snapshots during strict backup verification and test encrypted upgrade and rollback from Alpha.7.

## 4.21.0-alpha.7

**Known limitation** — The default provider cannot recover DynamoDB Streams mappings lost before Alpha.7. See the [pre-upgrade steps](docs/dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7).

- Restore [DynamoDB Streams](docs/dynamodbstreams-persistence.md) identities and shard mappings alongside Kinesis records and sequence numbers. This brings persistence coverage to 24 services.
- Verify fresh iterators, updates and deletion across recovery and add encrypted upgrade and rollback from Alpha.6.

## 4.21.0-alpha.6

- Restore [Lambda event source mappings for SQS](docs/lambda-persistence.md#sqs-event-source-mappings) with their UUIDs, targets, filters, batching settings, tags and enabled state.
- Start polling after function recovery and keep disabled mappings idle. Verify updates, deletion and fresh delivery to a restored alias.
- Extend encrypted upgrade and rollback coverage to Alpha.5. The service count remains 23.

## 4.21.0-alpha.5

- Persist [ACM certificates](docs/acm-persistence.md), private keys, tags and metadata only with snapshot encryption. This brings coverage to 23 services.
- Verify certificate export, import and deletion after recovery. Reject unencrypted ACM snapshots and malformed certificate material.
- Extend encrypted upgrade and rollback coverage to Alpha.4.

## 4.21.0-alpha.4

- Persist [Route 53 Resolver DNS Firewall](docs/route53resolver-persistence.md) domain lists, groups, rules, priorities, tags and VPC associations. This brings coverage to 22 services.
- Fix incremental domain updates and keep rule and domain counts current. Reject strict backups with missing VPC references.
- Extend encrypted upgrade and rollback coverage to Alpha.3.

## 4.21.0-alpha.3

- Restore [Amazon Data Firehose](docs/firehose-persistence.md) Direct PUT streams with S3 destinations and tags. This brings persistence coverage to 21 services.
- Preserve existing bucket and role settings during prefix-only updates. Verify fresh delivery after recovery and encrypted rollback to Alpha.2.

## 4.21.0-alpha.2

- Refresh the pinned Python 3.13.18 base image. Keep npm and GnuPG in the build stage and omit Git from the runtime.
- Bundle Node.js and Kinesis Mock for offline use. Build a [custom image](docs/kinesis-persistence.md#custom-node-runtime) for a different Kinesis Mock version or for initialization scripts that need additional tools.
- Compare Trivy reports by package and advisory. Extend encrypted rollback coverage to Alpha.1.

## 4.21.0-alpha.1

- Build one Docker image per workflow and verify its ID before recovery tests, upgrade tests, scanning and publication.
- Run up to four encrypted upgrade and rollback checks concurrently. Retain all ten previous paths and add stable 4.20.0.
- Cache Docker layers on branch builds and keep the required `persistence` check for branch protection.
- Require persistence for each new service starting with its first release. The stable Compose image remains 4.20.0.

## 4.20.0

Persistence now covers 20 services. The four additions support scheduled backups and configurable saves.

- Restore [Scheduler](docs/scheduler-persistence.md) groups, schedules and targets without replaying missed runs.
- Preserve [CloudWatch](docs/cloudwatch-persistence.md) metric and composite alarms, alarm history and metric samples.
- Recover [EC2 networking](docs/ec2-persistence.md) including VPCs, security groups, routes, gateways and network ACLs. Instances remain outside this scope.
- Restore [Kinesis](docs/kinesis-persistence.md) streams, shards and retained records with their sequence numbers. Use fresh iterators after recovery.
- Verify CloudFormation stack updates and deletion after recovery. Test encrypted upgrades and rollback from 4.19.0 and the 4.20.0 prereleases.
- Use separate Docker Hub credentials for image and overview publication.

Back up the volume before upgrading. Use encrypted storage for CloudWatch metrics and Kinesis working files, which JSON snapshot encryption leaves in plaintext.

## 4.20.0-rc.1

- Freeze the release scope at 20 persistent services. Document the four additions and their storage limits separately from stable 4.19.0.
- Check that Scheduler, CloudWatch, EC2 and Kinesis resources disappear on container recreation with persistence disabled.
- Include encrypted upgrade and rollback from Beta.1 in release checks.

## 4.20.0-beta.1

- Test all 20 persistent services together. Verify CloudFormation updates and deletion across Scheduler, EC2, CloudWatch and Kinesis after recovery.
- Add the encrypted Alpha.7 upgrade and rollback path to CI alongside the 4.19.0 stable upgrade and earlier alphas.

## 4.20.0-alpha.7

- Add [Kinesis Data Streams persistence](docs/kinesis-persistence.md), bringing the candidate to 20 persistent services. Restore shard topology, sequence numbers, retained records, retention settings and tags.
- Bundle Kinesis Mock for offline use. Check stream references in restored CloudFormation stacks and validate Kinesis snapshots during strict backup verification.

## 4.20.0-alpha.6

- Preserve [EC2 routes, gateways and network ACLs](docs/ec2-persistence.md) across restarts. Retain main table and subnet associations, NAT interface and address identities, rule numbers and tags.
- Validate restored network dependencies and CloudFormation references. Test encrypted upgrades from Alpha.5, routing changes and deletion after recovery.

## 4.20.0-alpha.5

- Restore [CloudWatch composite alarms and alarm history](docs/cloudwatch-persistence.md) without replaying actions. Record the time of each state change.
- Verify the CloudWatch metrics database during strict backup checks. Test historical aggregates and new alarm transitions after recovery.

## 4.20.0-alpha.4

- Add [EC2 network persistence](docs/ec2-persistence.md) for VPCs, subnets, security groups, ingress and egress rules and tags. Preserve network identities and reconcile generated defaults on restart.
- Check restored CloudFormation network references and extend the encrypted recovery suite to 19 services. Custom routes, gateways and ACL rules remain planned for Alpha.6.

## 4.20.0-alpha.3

- Persist [CloudWatch metric alarms](docs/cloudwatch-persistence.md), including tags, action settings and the last observed state. Resume supported evaluators without replaying actions on restore.
- Check alarm references before modifying recovered CloudFormation stacks. Extend restart and encrypted rollback coverage to 18 services.

## 4.20.0-alpha.2

- Persist [EventBridge Scheduler](docs/scheduler-persistence.md) groups, tags, schedules and target configuration across restarts and restores. Missed executions are not replayed.
- Validate Scheduler references in recovered CloudFormation stacks. Test encrypted upgrades from 4.19.0 and Alpha.1 with 17 services on the candidate.

## 4.20.0-alpha.1

- Use a dedicated Docker Hub overview credential for stable releases. Follow the [production secret setup](docs/RELEASING.md#configure-publishing-before-pushing-a-tag) to restrict the image token to Read & Write.
- Verify encrypted upgrades and rollback from 4.19.0 across all 16 supported services. This prerelease keeps the stable Compose default and Docker Hub overview unchanged.

## 4.19.0

- Expand persistence from 13 to 16 services with [KMS](docs/kms-persistence.md), [Route 53 and SES](docs/dns-email-persistence.md). KMS requires a snapshot key. Local DNS answers are opt-in.
- Check KMS key identity and alias targets before modifying restored CloudFormation stacks. Verify encrypted recovery, rollback and isolation across accounts and regions.
- Verify Maven downloads, retry transient failures and automate Docker Hub overview updates for the newest stable release.

Before upgrading from 4.18.0, [back up the volume](docs/persistence.md#build-and-upgrade)
and retain the original snapshot key. Resources held only in memory in the
previous version cannot be recovered from its snapshots.

## 4.19.0-rc.1

- Freeze functionality for the 16-service persistence release. Add encrypted upgrade and rollback checks from beta.1.
- Stop the image scan immediately if Docker cannot inspect the candidate image.
- Stop the scheduler cancellation test after the fourth callback and wait for the worker pool before checking both invocation counts.
- Update recovery examples and prepare the Docker Hub overview. Stable Compose defaults remain on 4.18.0.

## 4.19.0-beta.1

- Verify KMS key IDs, ARNs and alias targets before changing restored CloudFormation stacks.
- Test account and region isolation, rejection of damaged backups and encrypted upgrades from all three alphas and 4.18.0.

## 4.19.0-alpha.3

- Persist Route 53 hosted zones and records, plus SES v1 identities, templates and configuration sets. See [DNS and email persistence](docs/dns-email-persistence.md) for scope and local DNS setup.
- Exercise DNS resolution and SES rendering across backup recovery, forced restart and deletion. Add encrypted upgrades from alpha.2.

## 4.19.0-alpha.2

- Persist KMS keys, previous key material, aliases, policies, grants, tags and rotation settings in encrypted snapshots. See [KMS setup](docs/kms-persistence.md) for the required key file.
- Check KMS identity and alias targets during strict backup verification. Exercise ciphertext recovery through SSM and Secrets Manager across rotation, restore and forced restart.

## 4.19.0-alpha.1

- Verify and cache Maven downloads for Kinesis, JSONata and DynamoDB Local. Use a mirror with bounded retries on download failures.
- Wait for asynchronous analytics registration in tests covering disabled tracking.
- Automate Docker Hub overview updates after verified stable publication. Allow retrying the overview job independently.
- Keep 4.18.0 as the Compose default and encrypted upgrade source.

## 4.18.0

- Add [EventBridge, Step Functions and API Gateway persistence](docs/workflow-persistence.md), bringing coverage to 13 services. Interrupted Standard executions become aborted on recovery. REST stages retain their deployed configuration separately from draft edits.
- Check active REST deployments, target IDs and execution history order during strict backup and restore. Verify encrypted upgrades and rollback from 4.17.0 and the three prereleases with all 13 services.
- Update runtime dependencies and [review the image scan](docs/IMAGE-REPORTS.md). Verify Docker Hub `latest` against the tested stable image after publication.
- Back up existing volumes and retain the encryption key before upgrading. Restore the original backup before rolling back.

## 4.18.0-rc.1

- Verify the Docker Hub `latest` image ID after stable publication. Prerelease tags leave `latest` unchanged.
- Test encrypted upgrades and rollback from beta.1 in CI and document how to refresh a cached stable image.

## 4.18.0-beta.1

- Test encrypted upgrades and rollback with all ten services from 4.17.0 and all thirteen from 4.18.0-alpha.2.
- Verify that EventBridge delivers the same event to SQS and Step Functions after recovery.
- Protect scheduled backups with strict checks for missing active REST deployments, mismatched EventBridge target IDs and out-of-order execution histories.

## 4.18.0-alpha.2

- Persist user-defined EventBridge buses, rules and targets, Step Functions definitions and Standard execution history, and API Gateway REST APIs with deployed stages.
- Restore schedulers and API routing at startup. Preserve deployed snapshots separately from draft changes. Mark interrupted workflows aborted without replaying tasks.
- Extend encryption, diagnostics, strict backup checks and recovery tests to all 13 supported services. See the [recovery limits](docs/workflow-persistence.md).

## 4.18.0-alpha.1

- Update Pygments to 2.21.0 and npm’s bundled glob and minimatch to 13.0.7 and 10.2.6. Verify package checksums during the build and exercise the updated dependencies offline.
- Keep 4.17.0 as the stable Compose default and encrypted upgrade source. See the [security review](docs/IMAGE-REPORTS.md#4180-alpha1-security-review).

## 4.17.0

- Add persistence for IAM, Lambda, CloudFormation v2 and CloudWatch Logs, bringing the total to ten services. Restored stacks check supported resource references before changes.
- Verify scheduled backups before rotation. Add optional `--strict` checks for offline backup, verification and restore, plus redacted failure categories and UTC recovery times.
- Refresh Python and Kinesis dependencies. See the [image reports](docs/IMAGE-REPORTS.md).
- [Back up existing volumes](docs/persistence.md#build-and-upgrade) before upgrading. Keep the original encryption key. Roll back by restoring the pre-upgrade backup to a fresh volume with the previous image.
- Review [IAM credential handling](docs/iam-persistence.md), [Lambda deployment storage](docs/lambda-persistence.md) and [stack recovery limits](docs/stack-and-log-persistence.md). Linux AMD64 remains the supported platform.

## 4.17.0-rc.1

- Freeze the ten-service persistence feature set from beta.1 for release testing.
- Update the [release checklist](https://github.com/liddletech/nimbora-community/blob/v4.17.0-rc.1/docs/RELEASING.md#preview-4170-rc1) to test encrypted upgrades and rollback from both 4.16.0 and 4.17.0-beta.1.
- Keep the stable Compose default on 4.16.0. Use a separate volume when [testing RC.1](https://github.com/liddletech/nimbora-community/blob/v4.17.0-rc.1/README.md#test-4170-rc1-locally).

## 4.17.0-beta.1

- Validate snapshot pairs, encryption, S3 data, Lambda archive references and DynamoDB databases before rotating scheduled backups. Skip snapshots of active CloudFormation deployments.
- Add optional `--strict` checks to offline backup, verification and restore. Report recent failures and recovery times without exposing resource data.
- Check restored CloudFormation log group references alongside SSM parameters and SQS queues.
- Update Guava in the Kinesis client and refresh six existing Python dependencies. See the [image report](docs/IMAGE-REPORTS.md#4170-beta1-dependency-review).

## 4.17.0-alpha.5

- Persist CloudWatch Logs groups, streams, events, tags and retention settings.
- Restore CloudFormation v2 stacks and verify SSM and SQS references before changes.
- Mask resolved NoEcho values and mark interrupted operations failed without replay.
- Extend backup and recovery tests to ten services and verify Lambda logs across restarts.
- See [storage, recovery and limitations](docs/stack-and-log-persistence.md).

## 4.17.0-alpha.4

- Restore Lambda functions, ZIP packages, versions, aliases, tags, permissions and IAM role references.
- Extend backup and recovery tests to eight services and verify invocation after container recreation.
- See [Lambda persistence](docs/lambda-persistence.md) for storage requirements and exclusions.

## 4.17.0-alpha.3

- Persist IAM identities, policies, memberships, roles and instance profiles by account and partition.
- Restore long-lived IAM user access keys only with snapshot encryption enabled.

## 4.17.0-alpha.2

- Refresh Debian packages, npm tar, the Lambda runtime and Jackson for Kinesis and JSONata.
- Retry Maven downloads through a second mirror and verify every replacement JAR.
- Extend offline image checks for npm, Lambda runtime integrity and JSON processing.

## 4.17.0-alpha.1

- Start the milestone branch workflow for 4.17.0 and prepare Dependabot
  routing for Docker and GitHub Actions version updates.
- Replace the upstream Docker Hub overview with a Nimbora-Community
  quickstart. Check release documentation in CI and review it before tagging.
- Test encrypted upgrades and rollback from 4.16.0. Compose stays on
  4.16.0 and the prerelease remains Linux AMD64 only.

## 4.16.0

- Use `liddletech/nimbora-community:4.16.0` by default in Compose on Linux AMD64.
  Update `LOCALSTACK_IMAGE` if your shell or `.env` still pins an older tag.
- Review distribution details at `/_localstack/info`. Startup keeps local DNS
  available offline and no longer probes an external verification domain by default.
- Keep the existing persistence formats and service name. Follow the
  [upgrade guide](docs/persistence.md#build-and-upgrade) before upgrading an existing volume.
- Check encrypted upgrades and rollback from 4.15.0 and 4.16.0-rc.1 in the
  release workflow. Stable releases include image inventory and security reports.

## [4.16.0-rc.1](https://github.com/liddletech/nimbora-community/releases/tag/v4.16.0-rc.1)

- Start the 4.16.0 feature freeze. The release candidate targets Linux AMD64
  and reports `4.16.0rc1`. Multi-architecture publishing is deferred.
- Remove the upstream image migration warning and wait for gateway health in Compose examples.
- Use system DNS resolvers without a startup probe or a hardcoded public fallback.
  Set `DNS_SERVER` to choose an upstream or `DNS_VERIFICATION_DOMAIN` to test
  discovered resolvers. Local service names still resolve offline.
- Verify encrypted upgrade and rollback from both stable 4.15.0 and beta.1
  in the RC release workflow.
- Select the Docker Hub repository digest for generated release notes
  when the same image also has a local build name.
- Keep Compose on stable 4.15.0 and leave `latest` unchanged.

## [4.16.0-beta.1](https://github.com/liddletech/nimbora-community/releases/tag/v4.16.0-beta.1)

- Add a [release workflow](docs/RELEASING.md) with manual previews,
  version validation and approval before publishing to Docker Hub and GitHub.
- Transfer the tested image between jobs and verify its identity after
  publication. Attach image reports and generate release notes.
- Block releases with critical findings. Keep prereleases off `latest`.
- The runtime reports `4.16.0b1`. Compose still defaults to stable 4.15.0.

## 4.16.0-alpha.4 (tagged prerelease)

The local Linux amd64 image scan recorded zero critical findings, down
from three in alpha.3. High findings fell from 202 to 152.

- Refresh Python runtime and test pins, including Certifi, cryptography,
  pyOpenSSL and the Kinesis client. Generate local TLS certificates with
  cryptography and include the gateway hostname and loopback IP separately.
- Configure TLS protocol negotiation before accepting connections and
  verify HTTPS alongside HTTP on gateway startup in persistence tests.
- Align the Docker image's bundled Kinesis Netty modules to 4.2.22.Final.
  Validate their checksums, client loading and TLS initialization offline.
- Remove the unused `pixz` utility and its transitive libraries from the
  main image. Standard `xz` remains available.
- The runtime reports `4.16.0a4`. See the [remediation notes](docs/IMAGE-REPORTS.md#alpha4-remediation).

## 4.16.0-alpha.3 (development milestone)

- Add [Trivy image reporting](docs/IMAGE-REPORTS.md), weekly dependency
  checks, a CycloneDX SBOM, package inventory and GitHub SARIF uploads.
- Report vulnerability counts without enforcing severity thresholds.
  The runtime reports `4.16.0a3`.

## 4.16.0-alpha.2 (tagged prerelease)

- Run unit, lint, Docker persistence and CODEOWNERS checks on every PR
  targeting `main` or `release/*`. Test encrypted upgrades on PRs to `main`.
- Add an advisory release policy and disabled branch rulesets for use after
  4.16.0. See [branching](docs/BRANCHING.md) and [releasing](docs/RELEASING.md).
- Use Python 3.13.18 in both Dockerfiles. The alpha runtime reports `4.16.0a2`.

## 4.16.0-alpha.1 (development milestone)

- Check the internal gateway directly so Docker health works without external DNS.
- Identify Nimbora-Community in the startup banner, image labels and
  `/_localstack/info`. The runtime reports `4.16.0a1`.
- Default Compose to the published 4.15.0 image and container name
  `nimbora-community`. Preserve the service name, volume layout and API paths.
- Disable event reporting by default in Compose and the alpha image.
- Replace upstream automation with fork-specific CI, helper tests, ownership
  validation and Docker persistence checks. No workflow publishes images.

## 4.15.0

Nimbora-Community 4.15.0 adds opt-in persistence for SSM Parameter Store,
DynamoDB, S3, Secrets Manager, SQS and SNS. Build the local image
`nimbora-community:4.15.0` and select it with `LOCALSTACK_IMAGE`.
The [Compose example](.env.example) enables persistence for a fresh install.

- Save synchronously by default. SSM, Secrets Manager, SQS and SNS also
  support scheduled, shutdown and manual saves.
- Recover JSON snapshots from mirrors, optionally encrypt them and
  inspect per-service statistics. S3 bodies and DynamoDB database files
  require separate storage protection.
- Verify and restore offline backups or enable scheduled backups with
  automatic retention. Backups include only files already on disk.

**Upgrading from beta.2 or RC.1** — Keep your existing volume, save strategy
and encryption key. Flush pending writes and take a verified offline backup
before recreating the container. The snapshot and backup formats are unchanged.
The [next release](ROADMAP.md) will focus on the Rebranding Phase.

## 4.15.0-rc.1 (development milestone)

- Added a [release regression script](scripts/test_persistence.sh) for all
  six services. It verifies a pre-upgrade backup, tests encrypted migration
  or encrypted reuse, restores a scheduled backup and checks rollback on
  the original image. The beta.2 script remains available as a wrapper.
- Exercised upgrades from the six-service alpha image, beta.1 and encrypted
  beta.2. The snapshot and backup formats are unchanged from beta.2.
- Added a [Compose example](.env.example), configuration reference,
  troubleshooting guide and contributor documentation.

## [4.15.0-beta.2](https://github.com/liddletech/nimbora-community/tree/v4.15.0-beta.2)

- Added scheduled, shutdown and manual flush options for SSM, Secrets
  Manager, SQS and SNS. Synchronous writes remain the default.
- Deferred snapshots now share encryption and checksum work across writes.
- Added automatic backups, retention, per-service metrics, a flush
  endpoint and process-termination tests.

## [4.15.0-beta.1](https://github.com/liddletech/nimbora-community/tree/v4.15.0-beta.1)

- Added snapshot checksums, mirror recovery, optional AES-256-GCM JSON
  encryption, offline backup and restore, and aggregate monitoring.
- Added load-time migration for earlier snapshots and a six-service
  regression script.

## 4.15.0 development milestones

These alpha labels identify local builds. The last three services landed
together in one commit.

| Build | Persistence added |
| --- | --- |
| 4.15.0-alpha.5 | SQS queues and messages, SNS topics and subscriptions |
| 4.15.0-alpha.4 | Secrets Manager values, versions and stages |
| 4.15.0-alpha.3 | S3 metadata, object bodies, versions and multipart uploads |
| 4.15.0-alpha.2 | DynamoDB metadata, tags and TTL alongside native storage |
| 4.15.0-alpha.1 | Filesystem snapshot framework and SSM Parameter Store |

## 4.14.0

Upstream Community Edition baseline for the fork.
