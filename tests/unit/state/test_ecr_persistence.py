import json

import pytest
from moto.ecr.models import ECRBackend

from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def registry(state_account_id, state_region_name):
    backend = ECRBackend(state_region_name, state_account_id)
    repo = backend.create_repository(
        "app", None, {}, {"scanOnPush": True}, "MUTABLE", [{"Key": "team", "Value": "qa"}]
    )
    manifest = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "layers": [],
        }
    )
    for tag in ("first", "second"):
        backend.put_image(repo.name, manifest, tag)
    return backend


def test_ecr_round_trip(registry):
    from localstack.services.ecr.persistence import dump_backend, load_backend

    restored = ECRBackend(registry.region_name, registry.account_id)
    data = json.loads(json.dumps(dump_backend(registry)))
    load_backend(restored, data)
    assert dump_backend(restored) == data
    repo = restored.repositories["app"]
    assert repo.images[0].image_tags == ["first", "second"]
    assert restored.list_tags_for_resource(repo.arn)["tags"] == [{"Key": "team", "Value": "qa"}]
    restored.delete_repository("app", None, True)
    assert not dump_backend(restored)


@pytest.mark.parametrize("field", ["arn", "images", "created", "tags", "policy"])
def test_corrupt_ecr_is_atomic(registry, field):
    from localstack.services.ecr.persistence import dump_backend, load_backend

    data = json.loads(json.dumps(dump_backend(registry)))
    data["repositories"][0][field] = "invalid"
    restored = ECRBackend(registry.region_name, registry.account_id)
    with pytest.raises(SnapshotCorrupt):
        load_backend(restored, data)
    assert not restored.repositories


def test_encrypted_ecr_backup(registry, tmp_path, monkeypatch):
    import os

    from localstack.services.ecr.persistence import dump_backend, load_backend
    from localstack.state.backup import backup, restore
    from localstack.state.snapshot_io import JsonSnapshot

    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    account, region = registry.account_id, registry.region_name
    snapshot = JsonSnapshot(tmp_path / "source/ecr/state.json")
    data = dump_backend(registry)
    snapshot.save({account: {region: data}})
    for path in (snapshot.path, snapshot.mirror):
        assert registry.repositories["app"].arn.encode() not in path.read_bytes()
    backup(tmp_path / "source", tmp_path / "copy", strict=True)
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    state = JsonSnapshot(tmp_path / "restored/ecr/state.json").load()
    restored = ECRBackend(region, account)
    load_backend(restored, state[account][region])
    assert dump_backend(restored) == data


@pytest.mark.parametrize("field", ["digest", "tags", "pushed", "manifest"])
def test_invalid_image_does_not_replace_repositories(registry, field):
    from localstack.services.ecr.persistence import dump_backend, load_backend

    original = dump_backend(registry)
    data = json.loads(json.dumps(original))
    data["repositories"][0]["images"][0][field] = "invalid"
    with pytest.raises(SnapshotCorrupt):
        load_backend(registry, data)
    assert dump_backend(registry) == original
