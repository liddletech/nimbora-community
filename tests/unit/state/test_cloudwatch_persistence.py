import json

import pytest

from localstack.services.cloudwatch.models import CloudWatchStore, LocalStackMetricAlarm
from localstack.services.stores import AccountRegionBundle
from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def store(state_account_id, state_region_name):
    store = AccountRegionBundle("cloudwatch", CloudWatchStore)[state_account_id][state_region_name]
    alarm = LocalStackMetricAlarm(
        state_account_id,
        state_region_name,
        {
            "AlarmName": "requests",
            "ActionsEnabled": False,
            "MetricName": "Requests",
            "Namespace": "Example",
            "Period": 60,
            "EvaluationPeriods": 2,
            "Statistic": "Sum",
            "ComparisonOperator": "GreaterThanThreshold",
            "Threshold": 0.0,
            "Dimensions": [{"Name": "stage", "Value": "dev"}],
        },
    )
    alarm.alarm["StateValue"] = "ALARM"
    arn = alarm.alarm["AlarmArn"]
    store.alarms[arn] = alarm
    store.tags.update_tags(arn, {"env": "dev"})
    return store


def test_alarm_roundtrip(store):
    from localstack.services.cloudwatch.persistence import dump_store, load_store

    restored = AccountRegionBundle("cloudwatch", CloudWatchStore)[store._account_id][
        store._region_name
    ]
    load_store(restored, json.loads(json.dumps(dump_store(store))))
    (arn,) = store.alarms
    assert restored.alarms[arn].alarm == store.alarms[arn].alarm
    assert restored.tags.get_tags(arn) == {"env": "dev"}
    assert not restored.histories
    restored.alarms.clear()
    assert not dump_store(restored)


@pytest.mark.parametrize(
    "field,value",
    [
        ("AlarmArn", "other"),
        ("Period", 0),
        ("StateUpdatedTimestamp", "invalid"),
        ("ActionsEnabled", "false"),
    ],
)
def test_alarm_strict_verification(store, tmp_path, field, value):
    from localstack.services.cloudwatch.persistence import dump_store
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot

    data = dump_store(store)
    data["alarms"][next(iter(store.alarms))]["alarm"][field] = value
    root = tmp_path / "state"
    JsonSnapshot(root / "cloudwatch/state.json").save(
        {store._account_id: {store._region_name: data}}
    )
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_recovery_replaces_evaluator_without_invoking_actions(store):
    from localstack.services.cloudwatch.alarm_scheduler import AlarmScheduler

    scheduler = AlarmScheduler()
    (arn,) = store.alarms
    scheduler.schedule_metric_alarm(arn, restored=store.alarms[arn].alarm)
    first = scheduler.scheduled_alarms[arn]
    scheduler.schedule_metric_alarm(arn, restored=store.alarms[arn].alarm)
    assert first.is_cancelled
    assert list(scheduler.scheduled_alarms) == [arn]
    scheduler.delete_scheduler_for_alarm(arn)
    assert not scheduler.scheduled_alarms


@pytest.mark.parametrize("provider", ["cloudwatch", "cloudwatch_v2"])
def test_alarm_persistence_disabled(provider, monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.cloudwatch import persistence, provider_v2

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(provider_v2, "CloudwatchDatabase", lambda: None)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *args: pytest.fail("unexpected snapshot")
    )
    service = getattr(providers, provider).factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()


def test_composites_excluded(store):
    from localstack.services.cloudwatch.models import LocalStackCompositeAlarm
    from localstack.services.cloudwatch.persistence import dump_store

    item = LocalStackCompositeAlarm(
        store._account_id, store._region_name, {"AlarmName": "composite", "AlarmRule": "TRUE"}
    )
    store.alarms[item.alarm["AlarmArn"]] = item
    assert item.alarm["AlarmArn"] not in dump_store(store)["alarms"]


@pytest.mark.parametrize("filename", ["state.json", "state.json.mirror"])
def test_preload_alarm_evaluators(monkeypatch, tmp_path, filename):
    from unittest.mock import Mock

    from localstack import config
    from localstack.services import plugins

    monkeypatch.setattr(config, "EAGER_SERVICE_LOADING", False)
    monkeypatch.setattr(config.dirs, "data", str(tmp_path))
    require = Mock()
    monkeypatch.setattr(plugins.SERVICE_PLUGINS, "require", require)
    plugins.eager_load_services()
    require.assert_not_called()
    (tmp_path / "cloudwatch").mkdir()
    (tmp_path / "cloudwatch" / filename).touch()
    plugins.eager_load_services()
    require.assert_called_once_with("cloudwatch")
