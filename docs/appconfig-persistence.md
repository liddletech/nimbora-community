# AWS AppConfig hosted configuration

Available from 4.21.0-alpha.11. Enable `PERSISTENCE=1` and reuse the volume
mounted at `/var/lib/localstack`. When restricting services, include
`appconfig,appconfigdata`. Both APIs use one regional store per account
and count as one persistent service.

## Publish a configuration and read it

This example uses the local gateway, test credentials and the region from
`AWS_DEFAULT_REGION`. Run the creation steps once on an empty volume.

```python
import os

import boto3

session = boto3.Session(
    region_name=os.environ["AWS_DEFAULT_REGION"],
    aws_access_key_id="test",
    aws_secret_access_key="test",
)
endpoint = "http://localhost:4566"
control = session.client("appconfig", endpoint_url=endpoint)
data = session.client("appconfigdata", endpoint_url=endpoint)

app = control.create_application(Name="billing")["Id"]
env = control.create_environment(ApplicationId=app, Name="test")["Id"]
profile = control.create_configuration_profile(
    ApplicationId=app, Name="limits", LocationUri="hosted"
)["Id"]
version = control.create_hosted_configuration_version(
    ApplicationId=app,
    ConfigurationProfileId=profile,
    Content=b'{"limit":10}',
    ContentType="application/json",
    VersionLabel="initial",
)
control.start_deployment(
    ApplicationId=app,
    EnvironmentId=env,
    ConfigurationProfileId=profile,
    ConfigurationVersion=str(version["VersionNumber"]),
    DeploymentStrategyId="AppConfig.AllAtOnce",
)
```

After restarting, recreate the SDK clients and run just the retrieval step.
You can identify the application, environment and profile by name or ID.

```python
start = data.start_configuration_session(
    ApplicationIdentifier="billing",
    EnvironmentIdentifier="test",
    ConfigurationProfileIdentifier="limits",
)
response = data.get_latest_configuration(
    ConfigurationToken=start["InitialConfigurationToken"]
)
print(response["Configuration"].read())
token = response["NextPollConfigurationToken"]
```

Each poll consumes one token. For subsequent requests use the returned
token and wait for `NextPollIntervalInSeconds`. Unchanged versions return an
empty body. Tokens expire after 24 hours and are discarded when the process
stops. The emulator reports the poll interval without enforcing it.

## What survives recovery

- Applications, environments, hosted freeform profiles, names, descriptions and tags.
- Hosted version numbers, labels, content types and exact configuration bytes.
  Deleting a version leaves its number reserved.
- Completed deployment history and the active version for each environment
  and profile. Uploading a newer version leaves the current deployment active.

Only `AppConfig.AllAtOnce` deployments are supported. Deploy a previous
version again to switch back. Gradual deployments, automatic rollback,
monitors, external configuration sources, feature flag processing, validators,
extensions, deletion protection and KMS integration are outside this preview.
Remove environments using a profile before deleting it. Remove environments
and profiles before deleting the application.

## Protect and verify the snapshot

The snapshot at `appconfig/state.json` and its mirror follow the
[save and encryption settings](persistence-configuration.md). Configuration
bytes are Base64-encoded within the JSON. Set `PERSISTENCE_KEY_FILE` before
saving sensitive content to encrypt the snapshot. Strict backup verification
checks references, version counters, encoded content and active deployments.

[Build Alpha.11](../README.md#test-4210-alpha11-locally) and run these checks
from the repository root with disposable volumes.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-alpha.11
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

Look for `PASS AppConfig hosted versions` during upgrade, recovery, restart
and deletion, followed by `PASS all twenty-eight services`. The encrypted
upgrade from Alpha.10 seeds 27 services before adding AppConfig.
