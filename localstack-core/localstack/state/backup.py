"""Verified copies of the entire LocalStack state directory."""

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from cryptography.exceptions import InvalidTag

from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt


class StateChanged(ValueError):
    """The live volume changed while it was being copied."""


class EmptyState(ValueError):
    """No persisted data to back up yet."""


def _inventory(root: Path) -> dict[str, str]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a state directory at {root}")
    hashes = {}
    for directory, folders, files in root.walk(on_error=_raise):
        for name in files:
            path = directory / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Unsupported file in state directory: {path}")
            with path.open("rb") as stream:
                hashes[str(path.relative_to(root))] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    if not hashes:
        raise EmptyState("Empty state directory")
    return hashes


def _raise(error: OSError) -> None:
    raise error


def _destination(source: Path, target: Path) -> None:
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    if target.resolve().is_relative_to(source.resolve()):
        raise ValueError("Destination must be outside the source directory")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)


def _copy(source: Path, target: Path, expected: dict[str, str]) -> None:
    shutil.copytree(source, target, symlinks=True)
    target.chmod(0o700)
    if _inventory(target) != expected:
        raise ValueError("Copy failed integrity verification")


def _check_objects(metadata: dict, bucket: Path, hashes: dict[str, str]) -> None:
    if metadata.get("deleted"):
        return
    objects = [obj for obj in metadata["objects"] if "marker" not in obj]
    objects.extend(part for upload in metadata["uploads"] for part in upload["parts"])
    for item in objects:
        digest = item["file"]
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or hashes.get(str(bucket / digest)) != digest
        ):
            raise SnapshotCorrupt("Missing or damaged S3 object or multipart data")


_SNAPSHOTS = {
    "ssm/parameters.json",
    "dynamodb/metadata.json",
    "secretsmanager/secrets.json",
    "sqs/queues.json",
    "sns/topics.json",
    "iam/state.json",
    "lambda/state.json",
    "cloudformation/state.json",
    "logs/state.json",
    "events/state.json",
    "stepfunctions/state.json",
    "apigateway/state.json",
    "kms/state.json",
    "acm/state.json",
    "route53/state.json",
    "ses/state.json",
    "scheduler/state.json",
    "cloudwatch/state.json",
    "ec2/state.json",
    "kinesis/state.json",
    "firehose/state.json",
    "dynamodbstreams/state.json",
    "config/state.json",
    "ecr/state.json",
    "servicediscovery/state.json",
    "appconfig/state.json",
    "service-quotas/state.json",
    "route53resolver/state.json",
}


def _check_stacks(state: dict) -> None:
    for regions in state.values():
        for stacks in regions.values():
            if any(stack["status"].endswith("_IN_PROGRESS") for stack in stacks.values()):
                raise StateChanged("CloudFormation operation in progress")


def _check_workflows(name: str, state: dict) -> None:
    for regions in state.values():
        for store in regions.values():
            if not store:
                continue
            if name == "apigateway/state.json":
                for api, stages in store["active"].items():
                    deployments = store["deployments"].get(api, {})
                    if any(key not in deployments for key in stages.values()):
                        raise SnapshotCorrupt("Missing active REST deployment")
            elif name == "events/state.json":
                for bus in store["buses"].values():
                    for rule in bus["rules"].values():
                        for key, target in rule["targets"].items():
                            if target["Id"] != key:
                                raise SnapshotCorrupt("Mismatched EventBridge target ID")
            else:
                for execution in store["executions"]:
                    previous = 0
                    for event in execution["history"]:
                        if event["id"] <= previous:
                            raise SnapshotCorrupt("Unordered Step Functions history")
                        previous = event["id"]


def _lambda_archives(state: dict) -> set[tuple[str, str]]:
    archives = set()
    from localstack.services.lambda_.event_source_mapping.persistence import read_mappings

    for account, regions in state.items():
        for region, functions in regions.items():
            read_mappings(functions, account, region)
            for function in functions.values():
                for version in function["versions"].values():
                    for item in (version, *version.get("layers", [])):
                        if code := item.get("code"):
                            archives.add((code["s3_bucket"], code["s3_key"]))
    return archives


def _validate_copy(root: Path, hashes: dict[str, str]) -> None:
    """Reject torn snapshot pairs and invalid DynamoDB database copies."""
    # Read Lambda first to keep only the referenced keys in memory.
    archives = set()
    vpcs = set()
    firewall_vpcs = set()
    tables = set()
    streams = set()
    kinesis_arns = set()
    for name in sorted(hashes, key=lambda key: key != "lambda/state.json"):
        digest = hashes[name]
        if name.endswith(".json.mirror") and hashes.get(name.removesuffix(".mirror")) != digest:
            raise SnapshotCorrupt("Snapshot and mirror differ")
        is_bucket = name.startswith("s3/") and Path(name).match("s3/*/metadata.json")
        if name in _SNAPSHOTS or is_bucket:
            if hashes.get(name + ".mirror") != digest:
                raise SnapshotCorrupt("Missing or mismatched snapshot mirror")
            try:
                state = JsonSnapshot(root / name).verify_copy()
                if name == "lambda/state.json":
                    archives = _lambda_archives(state)
                elif name in {
                    "acm/state.json",
                    "config/state.json",
                    "ecr/state.json",
                    "route53/state.json",
                    "ses/state.json",
                    "scheduler/state.json",
                    "ec2/state.json",
                }:
                    # Reconstruct in isolation to check the serialized models without changing live state.
                    if name == "config/state.json":
                        from moto.config.models import ConfigBackend as Backend

                        from localstack.services.configservice.persistence import load_backend
                    elif name == "ecr/state.json":
                        from moto.ecr.models import ECRBackend as Backend

                        from localstack.services.ecr.persistence import load_backend
                    elif name == "acm/state.json":
                        from moto.acm.models import AWSCertificateManagerBackend as Backend

                        from localstack.services.acm.persistence import load_backend
                    elif name == "route53/state.json":
                        from moto.route53.models import Route53Backend as Backend

                        from localstack.services.route53.persistence import load_backend
                    elif name == "ec2/state.json":
                        from moto.ec2.models import EC2Backend as Backend

                        from localstack.services.ec2.persistence import load_backend
                    elif name == "scheduler/state.json":
                        from moto.scheduler.models import EventBridgeSchedulerBackend as Backend

                        from localstack.services.scheduler.persistence import load_backend
                    else:
                        from moto.ses.models import SESBackend as Backend

                        from localstack.services.ses.persistence import load_backend

                    for account, regions in state.items():
                        for region, data in regions.items():
                            load_backend(Backend(region, account), data)
                            if name == "ec2/state.json":
                                vpcs.update((account, region, key) for key in data["vpcs"])
                elif name == "service-quotas/state.json":
                    from localstack.services.servicequotas.persistence import validate_store

                    for regions in state.values():
                        for data in regions.values():
                            validate_store(data)
                elif name == "appconfig/state.json":
                    from localstack.services.appconfig.persistence import validate_store

                    for regions in state.values():
                        for data in regions.values():
                            validate_store(data)
                elif name == "servicediscovery/state.json":
                    from localstack.services.servicediscovery.persistence import validate_store

                    for account, regions in state.items():
                        for region, data in regions.items():
                            validate_store(data, account, region)
                elif name == "route53resolver/state.json":
                    from localstack.services.route53resolver.persistence import validate_store

                    for account, regions in state.items():
                        for region, data in regions.items():
                            validate_store(data, account, region)
                            firewall_vpcs.update(
                                (account, region, link["VpcId"])
                                for link in data["firewall_rule_group_associations"].values()
                            )
                elif name in {"kms/state.json", "cloudwatch/state.json", "firehose/state.json"}:
                    if name == "kms/state.json":
                        from localstack.services.kms.persistence import validate_store
                    elif name == "firehose/state.json":
                        from localstack.services.firehose.persistence import validate_store
                    else:
                        from localstack.services.cloudwatch.persistence import validate_store

                    for account, regions in state.items():
                        for region, data in regions.items():
                            validate_store(data, account, region)
                elif name == "dynamodb/metadata.json":
                    for account, data in state.items():
                        for region, metadata in data.get("regions", {}).items():
                            tables.update(
                                (account, region, table) for table in metadata["definitions"]
                            )
                elif name == "dynamodbstreams/state.json":
                    from localstack.services.dynamodbstreams.persistence import validate_state

                    validate_state(state)
                    for account, regions in state.items():
                        for region, entries in regions.items():
                            streams.update((account, region, table) for table in entries)
                elif name == "kinesis/state.json":
                    from localstack.services.kinesis.persistence import validate_state

                    validate_state(state)
                    for data in state.values():
                        kinesis_arns.update(data["streams"])
                elif name == "cloudformation/state.json":
                    _check_stacks(state)
                elif name in {
                    "apigateway/state.json",
                    "events/state.json",
                    "stepfunctions/state.json",
                }:
                    _check_workflows(name, state)
                elif is_bucket:
                    bucket = Path(name).parent
                    _check_objects(state, bucket, hashes)
                    if archives:
                        for obj in state.get("objects", []):
                            if "file" in obj:
                                archives.discard((bucket.name, obj["fields"]["key"]))
            except InvalidTag:
                raise SnapshotCorrupt(
                    "Snapshot authentication failed. Check PERSISTENCE_KEY_FILE"
                ) from None
            except (StateChanged, SnapshotCorrupt):
                raise
            except ValueError as exc:
                raise SnapshotCorrupt(
                    "Invalid snapshot version or encryption configuration"
                ) from exc
            except (TypeError, KeyError, AttributeError) as exc:
                raise SnapshotCorrupt("Invalid snapshot metadata") from exc
        if name == "cloudwatch/metrics.db" or (
            name.startswith("dynamodb/") and name.endswith(".db")
        ):
            service = "CloudWatch" if name == "cloudwatch/metrics.db" else "DynamoDB"
            if not (root / name).stat().st_size:
                raise sqlite3.DatabaseError(f"Empty {service} database")
            uri = (root / name).resolve().as_uri() + "?immutable=1"
            with closing(sqlite3.connect(uri, uri=True)) as database:
                if database.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise sqlite3.DatabaseError(f"{service} database integrity check failed")
                if service == "CloudWatch":
                    for table, columns in (
                        ("SINGLE_METRICS", "value"),
                        ("AGGREGATED_METRICS", "sample_count, sum, min, max"),
                    ):
                        database.execute(
                            f"SELECT account_id, region, metric_name, namespace, timestamp, dimensions, unit, storage_resolution, {columns} FROM {table} LIMIT 0"
                        )

    if streams - tables:
        raise SnapshotCorrupt("Missing DynamoDB table for stream")
    if streams:
        from localstack.services.dynamodbstreams.dynamodbstreams_api import get_kinesis_stream_name
        from localstack.utils.aws.arns import kinesis_stream_arn

        for account, region, table in streams:
            if (
                kinesis_stream_arn(get_kinesis_stream_name(table), account, region)
                not in kinesis_arns
            ):
                raise SnapshotCorrupt("Missing Kinesis stream for DynamoDB table")
    if firewall_vpcs - vpcs:
        raise SnapshotCorrupt("Missing EC2 VPC for DNS Firewall association")
    if archives:
        raise SnapshotCorrupt("Missing Lambda deployment package in S3")


def backup(source: Path, target: Path, *, scheduled: bool = False, strict: bool = False) -> None:
    """Publish a verified backup into a new directory after checking the source for changes."""
    _destination(source, target)
    expected = _inventory(source)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "backup"
        staged.mkdir(mode=0o700)
        _copy(source, staged / "state", expected)
        if _inventory(source) != expected:
            raise StateChanged("State changed during backup")
        manifest = {"version": 1, "files": expected}
        if scheduled or strict:
            _validate_copy(staged / "state", expected)
        if scheduled:
            manifest["scheduled"] = target.name
        (staged / "manifest.json").write_text(json.dumps(manifest))
        staged.rename(target)


def verify(source: Path, *, strict: bool = False) -> dict[str, str]:
    path = source / "manifest.json"
    if source.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a backup directory with a regular manifest")
    manifest = json.loads(path.read_bytes())
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise ValueError("Invalid backup manifest")
    if manifest.get("version") != 1:
        raise ValueError("Unsupported backup version")
    if _inventory(source / "state") != manifest["files"]:
        raise ValueError("Backup integrity verification failed")
    if strict:
        _validate_copy(source / "state", manifest["files"])
    return manifest["files"]


def restore(source: Path, target: Path, *, strict: bool = False) -> None:
    """Restore into a fresh state directory, leaving any existing volume untouched."""
    _destination(source, target)
    expected = verify(source, strict=strict)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "state"
        _copy(source / "state", staged, expected)
        staged.rename(target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for action in (backup, verify, restore):
        command = commands.add_parser(action.__name__)
        command.set_defaults(action=action)
        command.add_argument(
            "--strict",
            action="store_true",
            help="Check snapshot pairs, encryption, S3 bodies and SQLite integrity",
        )
        command.add_argument("source", type=Path)
        if action != verify:
            command.add_argument("target", type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    action(**args)
    print(f"{action.__name__} completed")


if __name__ == "__main__":
    main()
