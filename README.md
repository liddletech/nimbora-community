# Nimbora-Community

## Overview

Nimbora-Community is an independently maintained fork of
[LocalStack Community Edition](https://github.com/localstack/localstack)
based on version 4.14.0. It runs AWS-compatible services in Docker for
local development, integration testing and CI. Built-in persistence lets
you reuse test data across container restarts.

LiddleTech maintains this fork independently of the upstream LocalStack project.

## Persistence in 4.15.0

Nimbora-Community can preserve [SSM parameters](docs/ssm-persistence.md), [DynamoDB tables](docs/dynamodb-persistence.md), [S3 buckets and objects](docs/s3-persistence.md), [Secrets Manager secrets](docs/secretsmanager-persistence.md), and [SQS queues and SNS topics](docs/messaging-persistence.md) across container restarts.

Select the published image or a local build, then enable
`PERSISTENCE=1` in Docker Compose. Keep the same
volume mounted at `/var/lib/localstack` when recreating the container.

- Save changes immediately by default, or configure scheduled, shutdown or manual saves for SSM, Secrets Manager, SQS and SNS.
- Recover damaged JSON snapshots from mirrored copies and optionally encrypt snapshots with AES-256-GCM.
- Schedule backups with configurable retention and monitor per-service statistics at `/_localstack/persistence`.

See the [persistence guide](docs/persistence.md) for setup, service limitations, backups and recovery.

## Install

Nimbora-Community runs in Docker. Install Git and [Docker](https://docs.docker.com/get-docker/)
with Compose v2. The image includes `awslocal`, so you can run the examples
without installing a separate CLI.

For a fresh installation, clone the fork and pull the stable image from
[Docker Hub](https://hub.docker.com/r/liddletech/nimbora-community).
If you have existing data, [back up your volume](docs/persistence.md#build-and-upgrade)
before starting the new image.

```bash
git clone https://github.com/liddletech/nimbora-community.git
cd nimbora-community
docker pull liddletech/nimbora-community:4.15.0
```

Create a `.env` file in the repository root with the following settings.
If the file already exists, update the matching entries and keep your
existing volume path.

```dotenv
LOCALSTACK_IMAGE=liddletech/nimbora-community:4.15.0
PERSISTENCE=1
LOCALSTACK_VOLUME_DIR=./volume
```

Run `docker compose config --images` and confirm it prints
`liddletech/nimbora-community:4.15.0`. Exported shell variables override values in `.env`.

### Test 4.16.0-beta.1 locally

From the repository root, build the development image and select it for this shell.
Use a separate data directory for testing.

```bash
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.16.0b1 -t nimbora-community:4.16.0-beta.1 .
export LOCALSTACK_IMAGE=nimbora-community:4.16.0-beta.1
export LOCALSTACK_VOLUME_DIR=./volume-beta
```

Follow the quickstart below. The beta reports the Python package version `4.16.0b1`
at `/_localstack/health` and distribution details at `/_localstack/info`.
The Compose service remains `localstack`. Set `LOCALSTACK_DOCKER_NAME=localstack-main`
if scripts depend on the previous container name. See the [beta checks](docs/CONTRIBUTING.md#beta-checks) and [release preview](docs/RELEASING.md).

## Quickstart

Start the container and wait for the gateway to respond.

```bash
docker compose up -d localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
```

Create an SQS queue, recreate the container and retrieve the queue URL
in the same shell. Both commands should return the same URL.

```bash
queue="sample-$(date +%s)"
docker compose exec -T localstack awslocal sqs create-queue --queue-name "$queue"
docker compose up -d --force-recreate localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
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

See the [4.15.0 release notes](CHANGELOG.md#4150), [GitHub releases](https://github.com/liddletech/nimbora-community/releases) and [next release roadmap](ROADMAP.md).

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
