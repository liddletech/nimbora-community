"""Persist Scheduler configuration without replaying schedule executions."""

from moto.scheduler.models import EventBridgeSchedulerBackend, Schedule, scheduler_backends

from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.state.snapshot_io import SnapshotCorrupt

MUTATIONS = {
    "CreateScheduleGroup",
    "DeleteScheduleGroup",
    "CreateSchedule",
    "UpdateSchedule",
    "DeleteSchedule",
    "TagResource",
    "UntagResource",
}


def dump_backend(backend: EventBridgeSchedulerBackend) -> dict:
    groups = {}
    for name, group in backend.schedule_groups.items():
        tags = backend.list_tags_for_resource(group.arn)["Tags"]
        if name == "default" and not group.schedules and not tags:
            continue
        groups[name] = {
            "created": group.created_on,
            "modified": group.last_modified,
            "tags": tags,
            "schedules": {key: item.to_dict() for key, item in group.schedules.items()},
        }
    return {"groups": groups} if groups else {}


def load_backend(backend: EventBridgeSchedulerBackend, data: dict) -> None:
    restored = EventBridgeSchedulerBackend(backend.region_name, backend.account_id)
    for name, record in data["groups"].items():
        group = restored.create_schedule_group(name, record["tags"])
        group.created_on = record["created"]
        group.last_modified = record["modified"]
        for key, fields in record["schedules"].items():
            target = fields["Target"]
            if (
                fields["Name"] != key
                or fields["GroupName"] != name
                or not target.get("Arn")
                or not target.get("RoleArn")
                or not fields["ScheduleExpression"]
                or not fields["FlexibleTimeWindow"].get("Mode")
            ):
                raise SnapshotCorrupt("Invalid Scheduler configuration")
            # A saved cron start date can now predate Moto's creation-time cutoff.
            item = Schedule(
                region=backend.region_name,
                account_id=backend.account_id,
                group_name=name,
                name=key,
                description=fields["Description"],
                schedule_expression=fields["ScheduleExpression"],
                schedule_expression_timezone=fields["ScheduleExpressionTimezone"],
                flexible_time_window=fields["FlexibleTimeWindow"],
                target=target,
                state=fields["State"],
                kms_key_arn=fields["KmsKeyArn"],
                start_date=None,
                end_date=fields["EndDate"],
                action_after_completion=fields["ActionAfterCompletion"],
            )
            if item.arn != fields["Arn"]:
                raise SnapshotCorrupt("Scheduler ARN does not match the account, region or group")
            item.start_date = fields["StartDate"]
            item.creation_date = fields["CreationDate"]
            item.last_modified_date = fields["LastModificationDate"]
            group.add_schedule(item)
    backend.schedule_groups = restored.schedule_groups
    backend.tagger = restored.tagger


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table,
        MUTATIONS,
        "scheduler",
        scheduler_backends,
        dump_backend,
        load_backend,
    )
