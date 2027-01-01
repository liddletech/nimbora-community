import json

import pytest
from moto.config.models import ConfigBackend

from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import iam_role_arn


@pytest.fixture
def config_backend(state_account_id, state_region_name):
    backend = ConfigBackend(state_region_name, state_account_id)
    backend.put_configuration_recorder(
        {
            "name": "audit",
            "roleARN": iam_role_arn("audit", state_account_id, state_region_name),
        }
    )
    backend.put_delivery_channel({"name": "archive", "s3BucketName": "audit-bucket"})
    backend.start_configuration_recorder("audit")
    backend.put_config_rule(
        {
            "ConfigRuleName": "versioning",
            "Source": {"Owner": "AWS", "SourceIdentifier": "S3_BUCKET_VERSIONING_ENABLED"},
            "Scope": {"TagKey": "stage", "TagValue": "test"},
        },
        tags=[{"Key": "owner", "Value": "qa"}],
    )
    return backend


@pytest.mark.parametrize("mode", ["running", "stopped", "deleted"])
def test_config_round_trip(config_backend, mode):
    from localstack.services.configservice.persistence import dump_backend, load_backend

    if mode != "running":
        config_backend.stop_configuration_recorder("audit")
    if mode == "deleted":
        config_backend.delete_configuration_recorder("audit")
    restored = ConfigBackend(config_backend.region_name, config_backend.account_id)
    load_backend(restored, json.loads(json.dumps(dump_backend(config_backend))))
    for attr in ("recorders", "delivery_channels", "config_rules"):
        assert [v.to_dict() for v in getattr(restored, attr).values()] == [
            v.to_dict() for v in getattr(config_backend, attr).values()
        ]


@pytest.mark.parametrize("broken", ["channel", "arn", "status"])
def test_config_invalid_snapshot(config_backend, broken):
    from localstack.services.configservice.persistence import dump_backend, load_backend

    data = dump_backend(config_backend)
    if broken == "channel":
        data["channels"].clear()
    elif broken == "arn":
        data["rules"][0]["ConfigRuleArn"] += "-wrong"
    else:
        data["recorders"][0]["status"]["recording"] = "false"
    restored = ConfigBackend(config_backend.region_name, config_backend.account_id)
    with pytest.raises(SnapshotCorrupt):
        load_backend(restored, data)
    assert not restored.recorders and not restored.config_rules and not restored.delivery_channels


def test_encrypted_config_backup(config_backend, tmp_path, monkeypatch):
    import os

    from localstack.services.configservice.persistence import dump_backend, load_backend
    from localstack.state.backup import backup, restore
    from localstack.state.snapshot_io import JsonSnapshot

    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    account, region = config_backend.account_id, config_backend.region_name
    arn = config_backend.config_rules["versioning"].config_rule_arn
    config_backend.tag_resource(arn, [{"Key": "stage", "Value": "test"}])
    config_backend.untag_resource(arn, ["owner"])
    snapshot = JsonSnapshot(tmp_path / "source/config/state.json")
    snapshot.save({account: {region: dump_backend(config_backend)}})
    for path in (snapshot.path, snapshot.mirror):
        assert arn.encode() not in path.read_bytes()
        assert b"audit-bucket" not in path.read_bytes()
    backup(tmp_path / "source", tmp_path / "copy", strict=True)
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    state = JsonSnapshot(tmp_path / "restored/config/state.json").load()
    restored = ConfigBackend(region, account)
    load_backend(restored, state[account][region])
    assert restored.list_tags_for_resource(arn, 50)["Tags"] == [{"Key": "stage", "Value": "test"}]
