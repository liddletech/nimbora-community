"""Checkpoint CloudWatch metric alarms without invoking actions during restore."""

from datetime import datetime
from pathlib import Path

from localstack import config
from localstack.services.cloudwatch.alarm_scheduler import AlarmScheduler
from localstack.services.cloudwatch.models import (
    CloudWatchStore,
    LocalStackMetricAlarm,
    cloudwatch_stores,
)
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import cloudwatch_alarm_arn

MUTATIONS = {
    "PutMetricAlarm",
    "PutCompositeAlarm",
    "DeleteAlarms",
    "SetAlarmState",
    "EnableAlarmActions",
    "DisableAlarmActions",
    "TagResource",
    "UntagResource",
}
TIMESTAMPS = (
    "AlarmConfigurationUpdatedTimestamp",
    "StateUpdatedTimestamp",
    "StateTransitionedTimestamp",
)


def dump_store(store: CloudWatchStore) -> dict:
    alarms = {}
    for arn, item in store.alarms.items():
        if isinstance(item, LocalStackMetricAlarm):
            fields = dict(item.alarm)
            for key in TIMESTAMPS:
                fields[key] = fields[key].isoformat()
            alarms[arn] = {"alarm": fields, "tags": store.tags.get_tags(arn)}
    return {"alarms": alarms} if alarms else {}


def validate_store(data: dict, account: str, region: str) -> None:
    for arn, record in data["alarms"].items():
        fields = record["alarm"]
        if (
            arn != fields["AlarmArn"]
            or arn
            != cloudwatch_alarm_arn(fields["AlarmName"], account_id=account, region_name=region)
            or "AlarmRule" in fields
            or fields["StateValue"] not in ("ALARM", "OK", "INSUFFICIENT_DATA")
            or not isinstance(fields["ActionsEnabled"], bool)
            or not isinstance(record["tags"], dict)
            or not fields["ComparisonOperator"]
            or fields["EvaluationPeriods"] <= 0
            or fields.get("Period", 1) <= 0
            or any(
                not isinstance(fields[key], list)
                for key in ("AlarmActions", "OKActions", "InsufficientDataActions")
            )
        ):
            raise SnapshotCorrupt("Invalid CloudWatch metric alarm")
        for key in TIMESTAMPS:
            try:
                datetime.fromisoformat(fields[key])
            except (TypeError, ValueError) as exc:
                raise SnapshotCorrupt("Invalid CloudWatch alarm timestamp") from exc


def load_store(store: CloudWatchStore, data: dict) -> None:
    validate_store(data, store._account_id, store._region_name)
    for arn, record in data["alarms"].items():
        fields = dict(record["alarm"])
        for key in TIMESTAMPS:
            fields[key] = datetime.fromisoformat(fields[key])
        # The model initializes a new alarm in INSUFFICIENT_DATA. Keep the last
        # observed state so the next evaluation only signals a real transition.
        item = LocalStackMetricAlarm(store._account_id, store._region_name, fields.copy())
        item.alarm.update(fields)
        store.alarms[arn] = item
        store.tags.update_tags(arn, record["tags"])


def enable_persistence(service: Service, scheduler: AlarmScheduler) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "cloudwatch" / "state.json"),
        cloudwatch_stores,
        dump_store,
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
    for _, _, store in cloudwatch_stores.iter_stores():
        for arn, item in store.alarms.items():
            if isinstance(item, LocalStackMetricAlarm):
                scheduler.schedule_metric_alarm(arn, restored=item.alarm)
