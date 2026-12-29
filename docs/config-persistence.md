# AWS Config persistence

Available in 4.21.0-alpha.8. Set `PERSISTENCE=1`, mount the same volume at
`/var/lib/localstack` on every run and include `config` if you restrict
`SERVICES`. Use the same account and region when reading restored resources.

## What survives a restart

| Resource | Saved state |
| --- | --- |
| Configuration recorder | Name, role ARN, recording group, running or stopped status and recorded timestamps |
| Delivery channel | Name, S3 bucket, key prefix, KMS key ARN, SNS topic ARN and snapshot delivery frequency |
| Config rule | Supported managed rule definitions, rule IDs and ARNs, scope, input parameters, execution frequency and tags |

A stopped recorder stays stopped. Deleting a recorder can leave its delivery
channel in place. Recovery keeps that channel without recreating the recorder.
Deleting the last saved resource clears the regional state.

The snapshot stores configuration. Starting a recorder does not add automatic
resource discovery, historical timelines, S3 delivery or compliance evaluation.
Aggregators, conformance packs and retention settings are outside this snapshot.
Custom Lambda rules depend on the underlying provider's function lookup and
are outside the verified recovery scope.

## Upgrades and backups

Versions before Alpha.8 did not save Config definitions. Before stopping
an older container, export any definitions and rule tags you need. Reapply
them after upgrading and start only the recorders that were running.
Recreated rules can have new IDs and ARNs.

To save a reference copy, run this in Bash for each local account and region
using its configured AWS CLI profile and Python 3. The commands target the local gateway.
Keep the output private. Rule parameters may contain sensitive values.

```bash
(
  set -euo pipefail
  out=$(mktemp -d ./config-export.XXXXXXXX)
  echo "Saving AWS Config definitions in $out"
  cli=(aws --endpoint-url http://localhost:4566 configservice)
  for op in describe-configuration-recorders describe-configuration-recorder-status \
            describe-delivery-channels describe-config-rules; do
    "${cli[@]}" "$op" --output json > "$out/$op.json"
  done
  python3 -c 'import json, sys
for rule in json.load(sys.stdin)["ConfigRules"]:
    print(rule["ConfigRuleArn"])' < "$out/describe-config-rules.json" > "$out/arns"
  while read -r arn; do
    "${cli[@]}" list-tags-for-resource --resource-arn "$arn" --output json > "$out/${arn##*/}.json"
  done < "$out/arns"
)
```

These describe responses include read-only fields. When reapplying rules,
omit IDs, ARNs and service-generated status fields. Recreate the recorder
before the delivery channel.

The snapshot at `config/state.json` under the state directory follows the
[configured save strategy](persistence-configuration.md#choose-a-durability-policy).
A configured `PERSISTENCE_KEY_FILE` encrypts the snapshot and its mirror.
Strict backup verification checks the rule identities and rejects a running
recorder without a delivery channel. Referenced IAM roles, buckets and topics
are managed by their respective services.

## Verify recovery

[Build Alpha.10](../README.md#test-4210-alpha10-locally) and run these checks
from the repository root. They use disposable volumes.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-alpha.10
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

Look for `PASS AWS Config` during upgrade, recovery, restart and deletion,
then `PASS all twenty-seven services`. The encrypted upgrade from Alpha.7
seeds 24 services and creates Config definitions after the upgrade.
