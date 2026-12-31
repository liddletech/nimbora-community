# Nimbora-Community

## Overview

Nimbora-Community is an independently maintained fork of
[LocalStack Community Edition](https://github.com/localstack/localstack)
based on version 4.14.0. It runs AWS-compatible services in Docker for
local development, integration testing and CI. Built-in persistence lets
you reuse test data across container restarts. Version 4.20.0 brings the total to **20 persistent services**.
It adds [EventBridge Scheduler](docs/scheduler-persistence.md),
[CloudWatch alarms and metrics](docs/cloudwatch-persistence.md),
[EC2 networking](docs/ec2-persistence.md) and [Kinesis Data Streams](docs/kinesis-persistence.md).

LiddleTech maintains this fork independently of the upstream LocalStack project.

## Persistence in 4.20.0

Nimbora-Community can preserve [SSM parameters](docs/ssm-persistence.md), [DynamoDB tables](docs/dynamodb-persistence.md), [S3 buckets and objects](docs/s3-persistence.md), [Secrets Manager secrets](docs/secretsmanager-persistence.md), and [SQS queues and SNS topics](docs/messaging-persistence.md) across container restarts.

Also supported are [IAM](docs/iam-persistence.md), [Lambda](docs/lambda-persistence.md), [CloudFormation and CloudWatch Logs](docs/stack-and-log-persistence.md), and [EventBridge, Step Functions and API Gateway](docs/workflow-persistence.md).

[KMS](docs/kms-persistence.md) requires a 32-byte snapshot key to retain key material.
[Route 53 and SES](docs/dns-email-persistence.md) retain hosted zones, records,
identities, templates and configuration sets. Local DNS answers are opt-in
with `ROUTE53_LOCAL_DNS=1`. See the [full service matrix](docs/persistence.md#persistence-support).

Select the published image or a local build, then enable
`PERSISTENCE=1` in Docker Compose. Keep the same
volume mounted at `/var/lib/localstack` when recreating the container.

- Save changes immediately by default, or configure scheduled, shutdown or manual saves for all supported services except S3 and DynamoDB.
- Recover damaged JSON snapshots from mirrored copies and optionally encrypt snapshots with AES-256-GCM.
- Schedule backups with configurable retention and monitor per-service statistics at `/_localstack/persistence`.

See the [persistence guide](docs/persistence.md) for setup, service limitations, backups and recovery.

## Install

Nimbora-Community runs in Docker. Install Git and [Docker](https://docs.docker.com/get-docker/)
with Compose v2. The image includes `awslocal`, so you can run the examples
without installing a separate CLI.

For a fresh installation, clone the fork and pull the stable image from
[Docker Hub](https://hub.docker.com/r/liddletech/nimbora-community).
If you have existing data, check the [upgrade policy](docs/UPGRADE-POLICY.md) and [back up your volume](docs/persistence.md#build-and-upgrade)
before starting the new image.

```bash
git clone https://github.com/liddletech/nimbora-community.git
cd nimbora-community
docker pull liddletech/nimbora-community:4.20.0
```

Create a `.env` file in the repository root with the following settings.
If the file already exists, update the matching entries and keep your
existing volume path.

```dotenv
LOCALSTACK_IMAGE=liddletech/nimbora-community:4.20.0
PERSISTENCE=1
LOCALSTACK_VOLUME_DIR=./volume
```

Run `docker compose config --images` and confirm it prints
`liddletech/nimbora-community:4.20.0`. Exported shell variables override values in `.env`.

### Test 4.20.0 locally

To build the stable image from a separate `v4.20.0` checkout, run
`docker build -t nimbora-community:4.20.0 .` there. For this development
branch, use the Beta.1 commands below.

### Test 4.21.0-beta.1 locally

Beta.1 checks recovery across all 29 services. It verifies a restored CloudFormation queue export and fresh Firehose delivery to S3. The separate [Lambda test](docs/lambda-persistence.md#verify-a-restart) requires a trusted Docker host.

Alpha.12 adds [Service Quotas](docs/servicequotas-persistence.md) reads and local overrides for VPC, EC2 and Lambda, bringing persistence coverage to 29 services. Overrides affect quota queries only.

Alpha.11 adds [AWS AppConfig](docs/appconfig-persistence.md) hosted configurations and immediate deployments. Start a new AppConfig Data session after a restart.

Alpha.10 adds [AWS Cloud Map](docs/servicediscovery-persistence.md) HTTP namespaces, service discovery, custom health and tags.

Alpha.9 adds [private ECR repositories](docs/ecr-persistence.md), policies, tags and image manifests. Docker login, push and pull are outside this release.

Alpha.8 restores [AWS Config](docs/config-persistence.md) recorders, delivery channels and rules. [Export existing Config definitions](docs/config-persistence.md#upgrades-and-backups) before stopping an older container.

**Upgrading from an earlier version?** The default provider cannot reconstruct lost DynamoDB Streams mappings. Follow the [stream upgrade steps](docs/dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7) before stopping your container.

The image includes Node.js and Kinesis Mock. Build tools such as npm, npx,
Git and GnuPG are absent at runtime. Review [custom Kinesis versions](docs/kinesis-persistence.md#custom-node-runtime)
and any initialization scripts that require those tools before upgrading.
The recovery test updates and deletes a restored CloudFormation stack spanning the four services added in 4.20.0.

Build from the repository root to run the [29-service recovery checks](docs/persistence.md#test-upgrades-rollback-and-crash-recovery).
These tests use disposable volumes and a temporary encryption key.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-beta.1
docker build -t "$LOCALSTACK_IMAGE" .
bash scripts/test_runtime_dependencies.sh
bash scripts/test_persistence_disabled.sh
bash scripts/test_dynamodbstreams_persistence.sh
bash scripts/test_persistence.sh
```

The [release checks](docs/CONTRIBUTING.md#release-checks) cover stable 4.19.0,
stable 4.20.0 and the preceding 4.21.0 prerelease. Unset `LOCALSTACK_IMAGE` before using
the published image in Compose.

Check the runtime version (`4.21.0b1` for Beta.1, `4.20.0` for stable) at `/_localstack/health` and distribution details at `/_localstack/info`.
The Compose service remains `localstack`. Set `LOCALSTACK_DOCKER_NAME=localstack-main`
if scripts depend on the previous container name. See the [release checks](docs/CONTRIBUTING.md#release-checks) and [release preview](docs/RELEASING.md).

The container uses the first eligible system DNS resolver without a startup probe.
Set `DNS_SERVER` to choose a specific upstream, or `DNS_VERIFICATION_DOMAIN`
to check discovered resolvers against a domain you control. With no upstream,
the built-in DNS server can still resolve `localhost.localstack.cloud` and its
service subdomains.

## Quickstart

Use Docker Compose with `--wait` support so the gateway is healthy before running curl.

```bash
docker compose up -d --wait localstack
docker compose exec -T localstack curl -fsS --max-time 10 http://localhost:4566/_localstack/health
```

Create an SQS queue, recreate the container and retrieve the queue URL
in the same shell. Both commands should return the same URL.

```bash
queue="sample-$(date +%s)"
docker compose exec -T localstack awslocal sqs create-queue --queue-name "$queue"
docker compose up -d --wait --force-recreate localstack
docker compose exec -T localstack curl -fsS --max-time 10 http://localhost:4566/_localstack/health
docker compose exec -T localstack awslocal sqs get-queue-url --queue-name "$queue"
```

## Running

Run `docker compose ps` to check the active image and container status.
Use `docker compose logs -f localstack` to follow startup. To stop the
container and keep the host data, run `docker compose stop localstack`.

See the [configuration reference](docs/persistence-configuration.md) for
save strategies, encryption and automatic backups.

## Usage

See the [Nimbora-Community persistence guide](docs/persistence.md) for fork-specific features. The following links cover upstream LocalStack usage.

- [LocalStack Configuration](https://docs.localstack.cloud/references/configuration/)
- [LocalStack in CI](https://docs.localstack.cloud/user-guide/ci/)
- [LocalStack Integrations](https://docs.localstack.cloud/user-guide/integrations/)
- [LocalStack Tools](https://docs.localstack.cloud/user-guide/tools/)
- [Understanding LocalStack](https://docs.localstack.cloud/references/)
- [Frequently Asked Questions](https://docs.localstack.cloud/getting-started/faq/)

Upstream LocalStack UI clients include the following.

- [LocalStack Web Application](https://app.localstack.cloud)
- [LocalStack Desktop](https://docs.localstack.cloud/user-guide/tools/localstack-desktop/)
- [LocalStack Docker Extension](https://docs.localstack.cloud/user-guide/tools/localstack-docker-extension/)

## Releases

See the [4.20.0 release notes](CHANGELOG.md#4200), [GitHub releases](https://github.com/liddletech/nimbora-community/releases) and [release roadmap](ROADMAP.md).

## Contributing

If you are interested in contributing to Nimbora-Community, here are a few ways to get started.

- Start by reading our [contributing guide](docs/CONTRIBUTING.md).
- Check out our [development environment setup guide](docs/development-environment-setup/README.md).
- Navigate our codebase and [open issues](https://github.com/liddletech/nimbora-community/issues).

We are thankful for all the contributions and feedback we receive.

## License

Copyright (c) 2017-2026 LocalStack maintainers and contributors.

Copyright (c) 2016 Atlassian and others.

See the [original license notice](LICENSE.txt), [Apache License 2.0](LICENSES/Apache-2.0) and [fork attribution](NOTICE). By downloading and using this software you agree to the [End-User License Agreement (EULA)](docs/end_user_license_agreement).
