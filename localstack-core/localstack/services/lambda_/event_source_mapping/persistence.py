"""Store SQS mapping definitions with their Lambda function, never live pollers."""

from datetime import datetime
from uuid import UUID

from localstack.services.lambda_.api_utils import function_locators_from_arn
from localstack.services.lambda_.invocation.models import LambdaStore
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import (
    extract_service_from_arn,
    get_partition,
    lambda_event_source_mapping_arn,
    lambda_function_arn,
)
from localstack.utils.event_matcher import validate_event_pattern


def _matches_target(arn: str, name: str, account: str, region: str, function: dict) -> bool:
    target = lambda_function_arn(name, account, region)
    if arn == target:
        return True
    if not arn.startswith(target + ":"):
        return False
    qualifier = arn[len(target) + 1 :]
    return qualifier in function["versions"] or qualifier in function["aliases"]


def dump_mappings(store: LambdaStore, functions: dict, workers: dict | None) -> None:
    for uid, mapping in list(store.event_source_mappings.items()):
        if (
            not (source := mapping.get("EventSourceArn"))
            or extract_service_from_arn(source) != "sqs"
        ):
            continue
        # Delete removes the worker before its asynchronous store cleanup. During updates
        # the previous worker can still report Disabling for an enabled replacement.
        if workers is not None:
            worker = workers.get(uid)
            if worker is None:
                continue
            enabled = worker.enabled
        else:
            if mapping["State"] == "Deleting":
                continue
            enabled = mapping["State"] not in ("Disabling", "Disabled")
        target = mapping["FunctionArn"]
        name, _, _, _ = function_locators_from_arn(target)
        function = functions.get(name)
        if not function or not _matches_target(
            target, name, store._account_id, store._region_name, function
        ):
            continue
        config = mapping.copy()
        for key in ("Tags", "Enabled", "LastProcessingResult"):
            config.pop(key, None)
        config["LastModified"] = mapping["LastModified"].isoformat()
        config["State"] = "Enabled" if enabled else "Disabled"
        function.setdefault("mappings", {})[uid] = {
            "config": config,
            "tags": store.tags.get_tags(mapping["EventSourceMappingArn"]),
        }


def read_mappings(functions: dict, account: str, region: str) -> dict:
    """Validate before creating any workers, including during offline verification."""
    result = {}
    try:
        for name, function in functions.items():
            for uid, record in function.get("mappings", {}).items():
                config = record["config"].copy()
                source = config["EventSourceArn"].split(":")
                batch = config["BatchSize"]
                window = config["MaximumBatchingWindowInSeconds"]
                if (
                    uid in result
                    or str(UUID(uid)) != uid
                    or config["UUID"] != uid
                    or config["EventSourceMappingArn"]
                    != lambda_event_source_mapping_arn(uid, account, region)
                    or not _matches_target(config["FunctionArn"], name, account, region, function)
                    or len(source) != 6
                    or source[:4] != ["arn", get_partition(region), "sqs", region]
                    or not source[4]
                    or not source[5]
                    or config["State"] not in ("Enabled", "Disabled")
                    or type(batch) is not int
                    or not 1 <= batch <= 10000
                    or type(window) is not int
                    or not 0 <= window <= 300
                    or (batch > 10 and not window)
                    or not all(isinstance(value, str) for value in record["tags"].values())
                ):
                    raise ValueError
                for item in config.get("FilterCriteria", {}).get("Filters", []):
                    if not isinstance(item["Pattern"], str) or not validate_event_pattern(
                        item["Pattern"]
                    ):
                        raise ValueError
                config["LastModified"] = datetime.fromisoformat(config["LastModified"])
                result[uid] = (config, record["tags"])
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise SnapshotCorrupt("Invalid Lambda SQS event source mapping") from exc
    return result
