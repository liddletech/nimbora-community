# AWS Cloud Map HTTP discovery

Available from 4.21.0-alpha.10. Enable `PERSISTENCE=1` and reuse the volume
mounted at `/var/lib/localstack`. If you set `SERVICES`, include
`servicediscovery`. Each account and region has its own registry.

## Connect locally

Boto3 normally prepends `data-` to the hostname for discovery requests.
Disable host-prefix injection to send those requests to the same local
gateway as registration. The example uses test credentials, the region in
`AWS_DEFAULT_REGION` and an existing HTTP namespace and service.

```python
import os

import boto3
from botocore.config import Config

client = boto3.client(
    "servicediscovery",
    endpoint_url="http://localhost:4566",
    region_name=os.environ["AWS_DEFAULT_REGION"],
    aws_access_key_id="test",
    aws_secret_access_key="test",
    config=Config(inject_host_prefix=False),
)
response = client.discover_instances(
    NamespaceName="apps",
    ServiceName="api",
    QueryParameters={"stage": "prod"},
    HealthStatus="HEALTHY",
)
print(response["Instances"])
```

## What survives a restart

| Resource | Persisted state |
| --- | --- |
| HTTP namespaces | IDs, names, descriptions, creation times and tags |
| Services | Namespace associations, IDs, descriptions, custom health settings, tags and discovery revisions |
| Instances | IDs, attributes, registration tokens and last reported custom health |
| Operations | Up to 1,000 recent operation results per account and region |

Create a namespace with `CreateHttpNamespace`. Pass the returned operation ID
to `GetOperation` and use `Operation.Targets.NAMESPACE` as the `NamespaceId`
for `CreateService`. Set `HealthCheckCustomConfig={"FailureThreshold": 1}` at
service creation to enable `UpdateInstanceCustomHealthStatus`.

Registering the same instance ID with a fresh request token replaces its
attributes. Registration and deregistration advance the discovery revision.
A health change alone leaves the revision unchanged. Use
`HealthStatus="ALL"` to see unhealthy instances. Services without a custom
health check ignore the health filter. Deregister instances before deleting
the service, then delete the empty namespace.

This preview supports HTTP discovery within one account. DNS namespaces,
Route 53 records, automatic container registration, active probes and
cross-account discovery are outside its scope. Operations complete locally
and immediately. Date filters for operation history are unsupported.

## Backup and recovery

The snapshot and mirror under `servicediscovery/state.json` in the state
directory follow the [save and encryption settings](persistence-configuration.md).
Strict backup verification checks namespace references, instance attributes,
health values and revision counters. Keep the original volume when rolling back
to an image without Cloud Map support.

[Build Alpha.11](../README.md#test-4210-alpha11-locally) and run the checks on
disposable volumes from the repository root.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-alpha.11
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

Look for `PASS Cloud Map HTTP discovery` during upgrade, recovery, restart
and deletion, followed by `PASS all twenty-eight services`. The encrypted
upgrade from Alpha.9 seeds 26 services before creating the first HTTP
namespace on Alpha.10.
