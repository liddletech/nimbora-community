import json

import pytest
from moto.scheduler.models import EventBridgeSchedulerBackend

from localstack.utils.aws import arns


@pytest.fixture
def scheduler_backend(state_region_name, state_account_id):
    backend = EventBridgeSchedulerBackend(state_region_name, state_account_id)
    backend.create_schedule_group("jobs", [{"Key": "stage", "Value": "local"}])
    for group, expression in [
        ("jobs", "cron(0 8 * * ? *)"),
        ("default", "at(2020-01-01T00:00:00)"),
    ]:
        item = backend.create_schedule(
            description="example",
            group_name=group,
            name="daily",
            schedule_expression=expression,
            schedule_expression_timezone="Europe/Paris",
            start_date=None,
            end_date=None,
            action_after_completion="NONE",
            kms_key_arn=None,
            state="DISABLED",
            flexible_time_window={"Mode": "FLEXIBLE", "MaximumWindowInMinutes": 5},
            target={
                "Arn": arns.sqs_queue_arn("queue", state_account_id, state_region_name),
                "RoleArn": arns.iam_role_arn("role", state_account_id, state_region_name),
                "Input": "private",
                "RetryPolicy": {"MaximumRetryAttempts": 0},
            },
        )
        item.start_date = 1
    return backend


def test_scheduler_roundtrip(scheduler_backend):
    from localstack.services.scheduler.persistence import dump_backend, load_backend

    backend = scheduler_backend
    restored = EventBridgeSchedulerBackend(backend.region_name, backend.account_id)
    data = dump_backend(backend)
    load_backend(restored, json.loads(json.dumps(data)))
    assert dump_backend(restored) == data
    for name, group in backend.schedule_groups.items():
        assert restored.get_schedule_group(name).to_dict() == group.to_dict()
        assert restored.get_schedule(name, "daily").to_dict() == group.schedules["daily"].to_dict()
        assert restored.list_tags_for_resource(group.arn) == backend.list_tags_for_resource(
            group.arn
        )


def test_deleted_scheduler_resources(scheduler_backend):
    from localstack.services.scheduler.persistence import dump_backend

    scheduler_backend.delete_schedule_group("jobs")
    scheduler_backend.delete_schedule("default", "daily")
    assert not dump_backend(scheduler_backend)


def test_strict_scheduler_backup_rejects_missing_target(scheduler_backend, tmp_path):
    from localstack.services.scheduler.persistence import dump_backend
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt

    backend = scheduler_backend
    data = dump_backend(backend)
    del data["groups"]["jobs"]["schedules"]["daily"]["Target"]["Arn"]
    root = tmp_path / "state"
    JsonSnapshot(root / "scheduler/state.json").save(
        {backend.account_id: {backend.region_name: data}}
    )
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_disabled_persistence_skips_scheduler_snapshot(monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.scheduler import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *args: pytest.fail("unexpected snapshot")
    )
    service = providers.scheduler.factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()


def test_scheduler_invalid_identity_does_not_replace_live_groups(scheduler_backend):
    from localstack.services.scheduler.persistence import dump_backend, load_backend
    from localstack.state.snapshot_io import SnapshotCorrupt

    data = dump_backend(scheduler_backend)
    data["groups"]["jobs"]["schedules"]["daily"]["Arn"] = "wrong"
    original = scheduler_backend.schedule_groups
    with pytest.raises(SnapshotCorrupt, match="ARN"):
        load_backend(scheduler_backend, data)
    assert scheduler_backend.schedule_groups is original
