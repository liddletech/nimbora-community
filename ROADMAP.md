# Nimbora-Community roadmap

## 4.22.0 — Security remediation and release tracking

Start from [4.21.0](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0)
on `release/4.22.0`. The goal is to resolve **all 74 high-severity findings**,
including the three with dependency constraints, and keep critical findings
at zero. Preserve all 29 persistent services and the existing AMD64 runtime.
Track [multi-architecture support](#multi-architecture-support--4220) separately
so an ARM64 build cannot hide an AMD64 regression.

| Milestone | Work | Acceptance check |
| --- | --- | --- |
| Alpha.1 | Set up the [shared GitHub Project](#release-tracking) and reproduce the [security inventory](#4210-security-inventory). | Link the repository, assign each finding to a work item and record the baseline image digest, scanner and database versions. |
| Alpha.2 | Resolve both AWS CLI docutils findings and pip’s bundled setuptools finding. | Verify both Python environments, CLI commands and package installation paths. Confirm all three affected copies are fixed or absent. |
| Alpha.3 | Address util-linux and Kerberos packages first, covering 48 occurrences. | Compare supported base images and vendor updates. Validate startup, file ownership, volume mounts and TLS. |
| Alpha.4 | Address the remaining 23 Debian occurrences, including SQLite, curl and the deferred Perl fix. | Verify each package family against the inventory. Test database recovery, downloads, DNS and offline startup. |
| Beta.1 | Add CI regression checks and validate [AMD64 and ARM64](#multi-architecture-support--4220) separately. | Publish a package inventory, SBOM and findings per image. Fail on new high or critical findings and report unresolved baseline items. |
| Beta.2 | Run the full recovery and upgrade matrix and repeat scans with current advisories. | Verify all 29 services, Lambda delivery, both DynamoDB Streams providers and encrypted rollback from 4.20.0, 4.21.0 and the preceding prerelease. Compare CI timings with 4.21.0. |
| RC.1 | Freeze scope, review outstanding findings and update release documentation. | Require evidence for all 74 resolutions and zero high or critical findings on each shipping image. Keep unresolved items open and flag release blockers. |
| Stable | Promote the verified commit through `main` and publish `v4.22.0`. | Verify release assets, image digests, `latest` and the Docker Hub overview. Close the release milestone and prepare the next version in the same project. |

### Release tracking

The [public 4.22.0 milestone](https://github.com/liddletech/nimbora-community/milestone/1)
groups this release’s issues. The private [Nimbora-Community Releases project](https://github.com/orgs/liddletech/projects/1)
links to the repository and tracks work across versions. Set stage, area,
priority and assignee on each item and link implementing PRs.

Start with [baseline verification](https://github.com/liddletech/nimbora-community/issues/59).
In addition to the package issues below, track [CI checks](https://github.com/liddletech/nimbora-community/issues/73),
[native images](https://github.com/liddletech/nimbora-community/issues/74),
[recovery](https://github.com/liddletech/nimbora-community/issues/75),
[release readiness](https://github.com/liddletech/nimbora-community/issues/76)
and [stable promotion](https://github.com/liddletech/nimbora-community/issues/77).

- [x] Create a board grouped by status with Backlog, Ready, In progress, In review, Blocked and Done.
- [x] Save views for the current release, security remediation, release blockers, future backlog and completed releases.
- [x] Seed 4.22.0 with the 13 package families below, CI checks, architecture validation, persistence regression and release preparation. Track the two docutils locations individually.
- [ ] For each security item, record affected CVEs and versions, the owner, planned fix, upstream status, next review date and links to before/after reports.
- [ ] At each stable release, retain completed history and move only explicitly deferred work to the next milestone. Reuse the same fields and views.

### 4.21.0 security inventory

See the [reproduction steps](docs/IMAGE-REPORTS.md#reproduce-the-4210-baseline) and [Alpha.1 results](docs/IMAGE-REPORTS.md#4220-alpha1-baseline-results).

The [published 4.21.0 reports](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0)
contain **25 distinct CVEs across 30 package names**. Counts below include each
affected package occurrence. The published Linux AMD64 digest is
`sha256:91f13ec3bc81882c9183076d5bf2ed0b144892bcf93697872348ace3a2b7526d`.

| Source package | High occurrences | Advisory IDs |
| --- | ---: | --- |
| [`util-linux`](https://github.com/liddletech/nimbora-community/issues/60) | 36 | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 |
| [`krb5`](https://github.com/liddletech/nimbora-community/issues/61) | 12 | CVE-2026-137717, CVE-2026-144713, CVE-2026-144715 |
| [`sqlite3`](https://github.com/liddletech/nimbora-community/issues/62) | 7 | CVE-2026-119373, CVE-2026-119374, CVE-2026-119379, CVE-2026-119586, CVE-2026-154739, CVE-2026-154740, CVE-2026-159452 |
| [`curl`](https://github.com/liddletech/nimbora-community/issues/63) | 4 | CVE-2026-12064, CVE-2026-8458 |
| [`ncurses`](https://github.com/liddletech/nimbora-community/issues/64) | 4 | CVE-2025-69720 |
| [`glibc`](https://github.com/liddletech/nimbora-community/issues/65) | 2 | CVE-2026-146838 |
| [`systemd`](https://github.com/liddletech/nimbora-community/issues/66) | 2 | CVE-2026-16742 |
| [`docutils`](https://github.com/liddletech/nimbora-community/issues/67) | 2 | CVE-2026-144963 |
| [`dpkg`](https://github.com/liddletech/nimbora-community/issues/68) | 1 | CVE-2026-91094 |
| [`acl`](https://github.com/liddletech/nimbora-community/issues/69) | 1 | CVE-2026-54369 |
| [`nss`](https://github.com/liddletech/nimbora-community/issues/70) | 1 | CVE-2026-149235 |
| [`perl`](https://github.com/liddletech/nimbora-community/issues/71) | 1 | CVE-2026-9538 |
| [`setuptools`](https://github.com/liddletech/nimbora-community/issues/72) | 1 | CVE-2025-47273 |

**Three occurrences have listed fixes.** The system and application AWS CLI
installations both require docutils through 0.19. Evaluate compatible CLI
releases or a supported packaging change that removes the vulnerable copies.
Verify `aws`, `awslocal`, CLI help and both environments with `pip check`.
The scan lists docutils 0.23.1 and setuptools 78.1.1 as fixes. Inspect pip’s
vendored dependency after upgrading pip. Updating standalone setuptools
leaves the affected bundled copy in place.

**The other 71 occurrences have no listed fix in the baseline.** The report
marks 70 affected and one deferred (`perl-base`). Recheck vendor advisories,
test patched packages or a supported base-image change and remove unused
runtime packages only after dependency and functional checks. Keep any
unavailable fixes visible as blockers with an owner and review date.

**Evidence for closure.** [Compare scans](docs/IMAGE-REPORTS.md#compare-two-image-scans)
of the original and candidate images with the same scanner and advisory
databases. Match package, advisory and installation location to verify
each resolution. Track new advisories separately. Suppressions, severity
changes and missing scanner coverage do not count as fixes.

## 4.21.0 — Service expansion, security and performance

Version 4.21.0 targets Linux AMD64 and supports **29 persistent services**,
up from 20 in 4.20.0. See the [release notes](CHANGELOG.md#4210) and
[promotion checklist](docs/RELEASING.md#4210-promotion-checklist). Five existing services
gain persistence and four new service APIs ship with persistence from day one.
The [persistence requirement](docs/CONTRIBUTING.md#persistence-for-new-services)
applies to every new service in this and future releases.
DynamoDB Streams counts once for both API support and persistence.
Lambda event source mappings extend an existing service and do not increase the count.

| Milestone | Work | Acceptance check |
| --- | --- | --- |
| Alpha.1 | Speed up CI and release verification | Build once per workflow. Run encrypted upgrades in parallel against the same image. Compare elapsed time and runner minutes with 4.20.0. |
| Alpha.2 | Reduce high severity findings | Compare image scans with the same database. Verify runtime dependencies, CLI commands and offline startup after each change. |
| Alpha.3 | Amazon Data Firehose | Persist Direct PUT delivery stream configuration, S3 destinations and tags. Deliver a fresh record after recovery. Exclude in-flight buffers and external delivery. |
| Alpha.4 | Route 53 Resolver | Restore DNS Firewall domain lists, groups, rules, priorities and VPC associations. Verify references after EC2 recovery. Scope covers configuration only. |
| Alpha.5 | AWS Certificate Manager (ACM) | Preserve certificate ARNs, metadata, tags and certificate material only with snapshot encryption. Check missing and wrong keys, deletion and absence of plaintext private keys in backups. |
| Alpha.6 | Lambda event source mappings | Start with SQS. Restore UUIDs, filters, batch settings and enabled state. Reconcile one poller per enabled mapping after queue and function recovery. Test disabled mappings and deletion. |
| Alpha.7 | DynamoDB Streams | Preserve stream identity, shard relationships, retained records and sequence numbers. Read old and new records with fresh iterators after restart. |
| Alpha.8 | AWS Config | Restore recorder definitions and recording status, delivery channels and rule definitions. Verify updates and stopped recorders after recovery. |
| CI performance before Alpha.9 | Raise upgrade concurrency, reduce redundant PR runs and report timings. Keep the Alpha.8 image version. | Measure the bounded upgrade matrix against the 18-source baseline. No tag or publication. |
| Alpha.9 | Amazon ECR repository API and persistence | Enable repository creation, lookup, deletion, tags, repository policies and lifecycle policies. Verify recovery and CloudFormation repository references. |
| Alpha.10 | AWS Cloud Map API and persistence | Restore HTTP namespaces, services, registered instances, attributes, custom health status and tags. Verify discovery and deregistration after recovery. |
| Alpha.11 | AWS AppConfig API and persistence | Restore applications, environments, profiles, hosted configuration versions, tags and basic deployment state. Fetch the active version with a fresh session after restart. |
| Alpha.12 | Service Quotas API and persistence | List services and default quotas. Retrieve applied quotas and restore local overrides. Verify isolation and reset to defaults after deleting an override and restarting. |
| Beta.1 | Cross-service recovery | Test all 29 services together. Exercise upgrades from 4.20.0, encrypted rollback, restored stack references and fresh Firehose and Lambda deliveries. |
| Beta.2 | Performance and security review | Recheck the full matrix at 29 services, compare runner time and review high findings against the same advisory database. |
| RC.1 | Freeze scope | Check security deltas, CI timings, support matrix, upgrade guide, changelog, README and Docker Hub overview. Run the hosted preview. |
| Stable | Promote to main | Verify the merge and preview before tagging. Check assets, matching image digests and the public overview. |

### CI measurements and safeguards

The [4.20.0 image job](https://github.com/liddletech/nimbora-community/actions/runs/51989662881/job/160744848489)
took 37m 03s. The first encrypted upgrade began after 5m 39s. Ten sequential
upgrade paths occupied most of the remaining time.

The [Alpha.1 preview](https://github.com/liddletech/nimbora-community/actions/runs/52116606342)
verified 11 paths in 12m 54s, using 51m 57s of active runner time.
The [tag run](https://github.com/liddletech/nimbora-community/actions/runs/52118156671)
reached verification in 14m 38s. Alpha.2 adds Alpha.1 as the twelfth source.
Alpha.3 adds encrypted upgrade and rollback from Alpha.2 as the thirteenth source.
Alpha.4 adds Alpha.3 as the fourteenth source.
Alpha.5 adds Alpha.4 as the fifteenth source.
Alpha.6 adds Alpha.5 as the sixteenth source.
Alpha.7 adds Alpha.6 as the seventeenth source.
Alpha.8 adds Alpha.7 as the eighteenth source.

- Export one image per run. Check its image ID in each worker and before publication.
  Run scanning alongside upgrade tests. Keep publication dependent on every required result.
- Run up to three [required upgrade paths](docs/UPGRADE-POLICY.md) concurrently.
  Keep the required check names and report failures by source version.
- Cache verified build inputs and Docker layers. Isolate untrusted PR caches from releases.
  Cancel superseded PR runs without cancelling tag deployments.
- Measure three comparable full runs. Aim for a median under 15 minutes from dispatch
  to verification, excluding production approval. Preserve rollback checks for every required source.

#### Phase 2 verification plan

The [Alpha.8 preview](https://github.com/liddletech/nimbora-community/actions/runs/52517345311)
took 22m 09s with four workers. Its 18 upgrade jobs spanned 20m 15s.
Combined job time was 84m 48s. The build took 61s and recovery took 234s.

1. **2A** raised concurrency to nine. The [post-merge Docker run](https://github.com/liddletech/nimbora-community/actions/runs/52527532657)
   completed in 9m 57s with all 18 sources.
2. **2B** selects two stable minor releases and the previous prerelease of the
   candidate version. Older builds move to a manual diagnostic. Keep full
   recovery, scan and rollback checks. The [post-merge Docker run](https://github.com/liddletech/nimbora-community/actions/runs/52534438908)
   finished in 5m 48s.
3. **2C**. [Reuse verified branch artifacts](docs/RELEASING.md#trusted-artifact-reuse) for up to 24 hours. Check the commit,
   version, workflow, image ID, digest, reports and expiration. Require fresh
   verification on missing or invalid evidence. Preserve production approval.
   At `541168fc`, the optimized preview took 1m 35s and full verification took 6m 47s.
4. **2D**. Reassess duplicate recovery work after measuring the bounded matrix.
5. **2E**. Measure three full previews with the same sources and record the
   median elapsed time and runner time separately.

### Dependency priorities

The [Alpha.2 comparison](docs/IMAGE-REPORTS.md#4210-alpha2-local-scan)
tracks changes against published Alpha.1. Keep the critical gate and compare
both images with the same advisory databases before promoting dependency changes.

- Keep npm and GnuPG available during the build. Verify the bundled Kinesis
  runtime and both CLI entry points offline.
- Track the AWS CLI constraint on docutils and the setuptools copy bundled
  in pip. Review new parent releases and base image updates for compatible fixes.
- Report new, removed and remaining findings by package and advisory. Never
  suppress a finding just to meet the release target.

### Persistence acceptance criteria for 4.21.0

For each addition, test recreation, strict backup verification, fresh-volume restore,
account and region isolation, updates, deletion followed by restart, and persistence
disabled. Check encrypted and plaintext behavior explicitly. Update the support
matrix and service guide with each feature. Keep the original volume for rollback.

### Service boundaries for 4.21.0

Read-only checks against the 4.20.0 image confirmed that DynamoDB Streams
`ListStreams` and AWS Config `DescribeConfigurationRecorders` respond. ECR
`DescribeRepositories` returned an unsupported service error.

- **DynamoDB Streams**. Test the default provider and the native v2 provider
  separately. Reconcile stream state with the restored table. Check expiry,
  stream disable and re-enable, and deletion. Treat temporary iterators as
  disposable. Lambda consumer checkpoints and replay guarantees are separate
  from stream storage. Alpha.6 covers SQS mappings.
- **AWS Config**. Persist supported Moto configuration through explicit snapshots.
  Automatic resource discovery, historical timelines and compliance evaluation
  require additional work beyond restoring definitions.
- **ECR**. Alpha.9 connects [private repositories](docs/ecr-persistence.md) to CloudFormation and snapshots.
  Repository metadata can support infrastructure tests. Docker login, push,
  pull, image layers and scanning require a separate registry implementation.
- **Cloud Map**. Alpha.10 supports [HTTP namespace discovery](docs/servicediscovery-persistence.md). DNS namespaces, DNS
  registration and automatic container discovery remain future work.
- **AppConfig**. Alpha.11 supports [hosted freeform configuration](docs/appconfig-persistence.md). Clients open
  new sessions after recovery. Defer gradual rollouts and automated rollback.
- **Service Quotas**. Alpha.12 keeps [local overrides](docs/servicequotas-persistence.md) separate from defaults. Cross-service quota enforcement is deferred.

### Backlog beyond 4.21.0

- **Backup inspection**. Show service inventory, sizes, snapshot versions and key
  requirements before restore without printing resource values or changing state.
- **Backup comparison**. Compare two manifests locally to identify changed services
  and missing files before a rollback.
- **Stream consumers**. Restore Lambda checkpoints and test replay and duplicate handling.

## 4.20.0 — Infrastructure and automation persistence

Version 4.20.0 adds four services to the 16 in 4.19.0.
See the [support matrix](docs/persistence.md#persistence-support) for storage limits.
Linux AMD64 remains the supported platform. [Multi-architecture builds](#backlog) are deferred.
The published `v4.20.0` tag is the base for `release/4.21.0`.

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
| Beta.2 | Performance and security review | Recheck the full matrix at 29 services, compare runner time and review high findings against the same advisory database. |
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

Beta.1 adds [strict backup checks](docs/persistence.md#strict-verification-in-4210) and verifies stack-managed log groups.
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

### Multi-architecture support — 4.22.0

- [ ] Build native Linux ARM64 and AMD64 images with platform-specific runtime checksums.
- [ ] Run persistence and recovery tests, generate SBOMs and scan each platform.
- [ ] Verify the combined manifest and pulls of the versioned and `latest` tags on both architectures.
