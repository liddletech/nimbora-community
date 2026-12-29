# Service Quotas local overrides

Available from 4.21.0-alpha.12. Include `service-quotas` if you restrict
`SERVICES`. To retain local overrides across container replacement, set
`PERSISTENCE=1` and reuse the volume at `/var/lib/localstack`.

## Supported queries

Use the AWS SDK or CLI service name `service-quotas`. The local catalog includes
25 VPC entries from Moto and selected EC2 and Lambda entries. These are
fixed test values for the running build. They can differ from your AWS account.

| Service | Example quota | Code | Local default |
| --- | --- | --- | ---: |
| `vpc` | VPCs per Region | `L-F678F1CE` | 5 |
| `ec2` | Standard On-Demand instances | `L-1216C47A` | 5 |
| `lambda` | Concurrent executions | `L-B99A9384` | 1000 |

- `ListServices` enumerates the catalog.
- `GetAWSDefaultServiceQuota` and `ListAWSDefaultServiceQuotas` always return
  the built-in values.
- `GetServiceQuota` and `ListServiceQuotas` include overrides for the requesting
  account and region. The three list APIs support pagination.

For comparison, see the [AWS CLI Service Quotas examples](https://docs.aws.amazon.com/cli/latest/userguide/cli_service-quotas_code_examples.html).
Only account-level quota queries are supported. This preview does not submit
quota increase requests to AWS, process support cases or enforce limits in
other services.

## Set, verify and reset an override

The local management endpoint takes an explicit 12-digit account ID and region
in its path. It requires no AWS signature. Keep the gateway on a trusted local
network. The example uses a disposable local account and the region from
`AWS_DEFAULT_REGION`. It changes the VPC quota to 12 and resets it to 5.

```bash
(
  set -eu
  export AWS_ACCESS_KEY_ID="$(python3 -c 'import secrets; print(secrets.randbelow(9*10**11)+10**11)')"
  export AWS_SECRET_ACCESS_KEY=test
  unset AWS_SESSION_TOKEN AWS_PROFILE
  region=${AWS_DEFAULT_REGION:?Set AWS_DEFAULT_REGION to your local test region}
  endpoint=http://localhost:4566
  url="$endpoint/_localstack/service-quotas/$AWS_ACCESS_KEY_ID/$region/vpc/L-F678F1CE"
  read_local_quota() {
    aws --endpoint-url "$endpoint" --region "$region" service-quotas "$1" \
      --service-code vpc --quota-code L-F678F1CE --query Quota.Value --output text
  }
  curl -fsS -X PUT "$url" -H 'Content-Type: application/json' -d '{"Value":12}'
  echo
  read_local_quota get-aws-default-service-quota
  read_local_quota get-service-quota
  curl -fsS -X DELETE "$url"
  echo
  read_local_quota get-service-quota
)
```

Use the same account and region for subsequent reads. For a manual restart
test, retain the test credentials and pause before the DELETE request.
PUT accepts a finite nonnegative number for an adjustable quota. DELETE
removes just that override. Repeating DELETE returns the default.

## Recovery

Only overrides are saved to `service-quotas/state.json` and its mirror in
the state directory. After an upgrade, unmodified quotas use the new image's
catalog. Strict backup verification rejects unknown codes, nonadjustable
overrides and invalid values. The usual [save strategy and encryption
settings](persistence-configuration.md) apply.

[Build Alpha.12](../README.md#test-4210-alpha12-locally) and run the checks
from the repository root. Both scripts use disposable containers and volumes.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-alpha.12
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

Look for `PASS Service Quotas` during upgrade, recovery, restart and deletion,
followed by `PASS all twenty-nine services`. The encrypted upgrade from
Alpha.11 seeds 28 services before creating the first override.
