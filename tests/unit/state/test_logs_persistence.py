import pytest
from moto.logs.models import LogsBackend

from localstack.services.logs.persistence import dump_groups, load_groups


@pytest.fixture
def backend(state_region_name, state_account_id):
    backend = LogsBackend(state_region_name, state_account_id)
    group = backend.create_log_group("demo", {})
    group.retention_in_days = 7
    group.create_log_stream("stream")
    group.streams["stream"].put_log_events([{"timestamp": 10, "message": "first"}])
    return backend


def test_restore_log_events_and_tags(backend):
    group = backend.groups["demo"]
    tags = {group.arn: {"env": "test"}}
    original = group.streams["stream"]
    restored = LogsBackend(backend.region_name, backend.account_id)
    restored_tags = {}
    load_groups(restored, restored_tags, dump_groups(backend, tags))
    assert restored_tags == tags
    assert restored.groups["demo"].retention_in_days == 7
    stream = restored.groups["demo"].streams["stream"]
    assert stream.creation_time == original.creation_time
    assert stream.stored_bytes == original.stored_bytes
    assert stream.events[0].to_filter_dict() == original.events[0].to_filter_dict()
    stream.put_log_events([{"timestamp": 11, "message": "next"}])
    assert stream.events[1].event_id > stream.events[0].event_id
    assert stream.upload_sequence_token == original.upload_sequence_token + 1
    restored.delete_log_group("demo")
    assert not dump_groups(restored, restored_tags)


def test_logs_disabled(monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.logs import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *args: pytest.fail("unexpected snapshot")
    )
    service = providers.logs.factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()
