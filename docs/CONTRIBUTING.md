# Contributing

We welcome contributions to Nimbora-Community! Please refer to the following sections to better understand how LocalStack works internally, how to set up local development environments, and how to contribute to the codebase.

## Sections

- [Contribution Guidelines](#contribution-guidelines)
- [Development Environment Setup](/docs/development-environment-setup/README.md)
- [LocalStack Concepts](/docs/localstack-concepts/README.md)
- [Testing](/docs/testing/README.md)

## Contribution Guidelines

We welcome feedback, bug reports, and pull requests!

For pull requests (PRs), please stick to the following guidelines:

* Before submitting a PR, verify that [an issue](https://github.com/liddletech/nimbora-community/issues) exists that describes the bug fix or feature you want to contribute. If there's no issue yet, please [create one](https://github.com/liddletech/nimbora-community/issues/new/choose).
* Fork `liddletech/nimbora-community` and follow the [branching guide](BRANCHING.md) when choosing a PR target.
* Add tests for any new features or bug fixes. Ideally, each PR increases the test coverage. Please read our [integration testing](testing/integration-tests/README.md) and [parity testing](testing/parity-testing/README.md) guides on how to write tests for AWS services.
* Follow the existing code style. Run `make format` and `make lint` before checking in your code.
  * Refer to [Development Environment Setup](/docs/development-environment-setup/README.md) if your local testing environment is not yet properly set up.
* Document newly introduced methods and classes with pydoc, and add inline comments to code that is not self-documenting.
* Separate unrelated changes into multiple PRs.
* When creating a PR, classify the size of your change with setting a semver label:
  * `semver: patch`: Small, non-breaking changes.
  * `semver: minor`: Bigger, non-breaking changes (like features or bigger refactorings).
  * `semver: major`: Breaking changes (no matter how big).

Please note that by contributing any code or documentation to this repository (by raising PRs, or otherwise) you explicitly agree to the [**Contributor License Agreement**](../.github/CLA.md).

## Release checks

Pull requests to `main` and `release/*` run lint, unit tests, CODEOWNERS,
release policy and Docker persistence checks. Helper tests depend on changed
paths. PRs to `main`, pushes to either branch family, version tags beginning
with `v` and manual Docker runs also check encrypted upgrade and rollback.
PR checks and manual previews require no publishing credentials. Only
[approved tag runs](RELEASING.md) publish images.

See [image reports](IMAGE-REPORTS.md) for local scans and CI artifacts.

After [building the release image](../README.md#test-4200-locally), run
the same Docker checks from the repository root. The script uses disposable
volumes and does not mount your Compose data directory.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.20.0
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.19.0
SEED_IMAGE=liddletech/nimbora-community:4.19.0 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.1
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.1 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.2
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.2 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.3
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.3 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.4
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.4 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.5
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.5 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.6
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.6 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-alpha.7
SEED_IMAGE=liddletech/nimbora-community:4.20.0-alpha.7 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-beta.1
SEED_IMAGE=liddletech/nimbora-community:4.20.0-beta.1 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
docker pull liddletech/nimbora-community:4.20.0-rc.1
SEED_IMAGE=liddletech/nimbora-community:4.20.0-rc.1 SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
```

For a trusted build, run the [Lambda invocation test](lambda-persistence.md#verify-a-restart)
with `bash scripts/test_lambda_persistence.sh`. This separate local test
mounts the Docker socket to start the Lambda runtime.
