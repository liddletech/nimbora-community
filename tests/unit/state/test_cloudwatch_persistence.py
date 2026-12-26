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


@pytest.fixture
def composite_store(store):
    from localstack.services.cloudwatch.models import LocalStackCompositeAlarm

    child = next(iter(store.alarms))
    item = LocalStackCompositeAlarm(
        store._account_id,
        store._region_name,
        {"AlarmName": "parent", "AlarmRule": f'ALARM("{child}")', "ActionsEnabled": False},
    )
    arn = item.alarm["AlarmArn"]
    store.alarms[arn] = item
    store.tags.update_tags(arn, {"kind": "parent"})
    item.alarm["StateValue"] = "ALARM"
    store.histories.append(
        {
            "AlarmName": "parent",
            "AlarmType": "CompositeAlarm",
            "HistoryItemType": "StateUpdate",
            "Timestamp": item.alarm["StateUpdatedTimestamp"],
            "HistoryData": "{}",
            "HistorySummary": "Alarm updated",
        }
    )
    return store


@pytest.mark.parametrize("deleted", [False, True])
def test_composite_recovery(composite_store, deleted):
    from localstack.services.cloudwatch.persistence import dump_store, load_store

    store = composite_store
    if deleted:
        store.alarms.clear()
    restored = AccountRegionBundle("cloudwatch", CloudWatchStore)[store._account_id][
        store._region_name
    ]
    load_store(restored, json.loads(json.dumps(dump_store(store))))
    assert restored.histories == store.histories
    assert restored.alarms.keys() == store.alarms.keys()
    for arn, alarm in store.alarms.items():
        assert isinstance(restored.alarms[arn], type(alarm))
        assert restored.alarms[arn].alarm == alarm.alarm
        assert restored.tags.get_tags(arn) == store.tags.get_tags(arn)


def test_invalid_history(composite_store):
    from localstack.services.cloudwatch.persistence import dump_store, validate_store

    data = dump_store(composite_store)
    data["histories"][0]["Timestamp"] = "invalid"
    with pytest.raises(SnapshotCorrupt):
        validate_store(data, composite_store._account_id, composite_store._region_name)


def test_invalid_metrics_database(tmp_path):
    import sqlite3

    from localstack.state.backup import backup, verify

    root = tmp_path / "state"
    (root / "cloudwatch").mkdir(parents=True)
    (root / "cloudwatch/metrics.db").write_bytes(b"broken")
    backup(root, tmp_path / "copy")
    with pytest.raises(sqlite3.DatabaseError):
        verify(tmp_path / "copy", strict=True)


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
