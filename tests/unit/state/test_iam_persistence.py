import os

import pytest
from moto.iam.models import IAMBackend
from moto.utilities.utils import get_partition

from localstack.services.iam.persistence import IamPersistence
from localstack.state.persistence import JsonSnapshot

DOCUMENT = '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"s3:ListAllMyBuckets","Resource":"*"}]}'


@pytest.fixture
def backend(state_account_id, state_region_name):
    iam = IAMBackend(get_partition(state_region_name), state_account_id)
    iam.create_user(state_region_name, "demo", tags=[{"Key": "test", "Value": "yes"}])
    iam.create_access_key("demo", status="Inactive")
    iam.create_group("team")
    iam.add_user_to_group("team", "demo")
    iam.create_role("reader", "{}", "/", None, "example", [], "3600")
    iam.create_instance_profile("worker", "/", ["reader"])
    policy = iam.create_policy("example", "/", DOCUMENT, "list", [])
    iam.create_policy_version(policy.arn, DOCUMENT, True)
    iam.attach_group_policy(policy.arn, "team")
    iam.attach_role_policy(policy.arn, "reader")
    iam.put_role_policy("reader", "inline", DOCUMENT)
    return iam


@pytest.mark.parametrize("encrypted", [False, True])
def test_iam_roundtrip(backend, encrypted, tmp_path, monkeypatch):
    monkeypatch.delenv("PERSISTENCE_KEY_FILE", raising=False)
    if encrypted:
        key = tmp_path / "key"
        key.write_bytes(os.urandom(32))
        monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    snapshot = JsonSnapshot(tmp_path / "iam" / "state.json")
    account, partition = backend.account_id, backend.region_name
    writer = IamPersistence(snapshot)
    writer.visit({account: {partition: backend}})
    writer.save()
    original = backend.get_user("demo").access_keys[0]
    for path in (snapshot.path, snapshot.mirror):
        assert original.secret_access_key.encode() not in path.read_bytes()
        assert original.access_key_id.encode() not in path.read_bytes()
    restored = IAMBackend(partition, account)
    IamPersistence(snapshot).visit({account: {partition: restored}})
    user = restored.get_user("demo")
    assert user.id == backend.get_user("demo").id
    assert restored.list_user_tags("demo") == backend.list_user_tags("demo")
    group = restored.get_group("team")
    assert group.users[0] is user
    role = restored.get_role("reader")
    assert restored.get_instance_profile("worker").roles[0] is role
    assert role.policies == backend.get_role("reader").policies
    policy = next(iter(group.managed_policies.values()))
    assert policy is role.managed_policies[policy.arn]
    assert policy is restored.get_policy(policy.arn)
    assert policy.attachment_count == 2
    assert policy.default_version_id == "v2"
    assert policy.next_version_num == 3
    assert len(user.access_keys) == int(encrypted)
    if encrypted:
        access = restored.access_keys[original.access_key_id]
        assert access is user.access_keys[0]
        assert access.secret_access_key == original.secret_access_key
        assert access.status == "Inactive"


@pytest.fixture
def accounts(backend, state_region_name):
    from localstack.utils.strings import short_uid

    other_id = str(int(short_uid(), 16)).zfill(len(backend.account_id))
    other = IAMBackend(backend.region_name, other_id)
    other.create_user(state_region_name, "demo", path="/other/")
    return {b.account_id: {b.region_name: b} for b in (backend, other)}


def test_account_isolation_and_deletion(accounts, backend, tmp_path):
    snapshot = JsonSnapshot(tmp_path / "iam" / "state.json")
    writer = IamPersistence(snapshot)
    writer.visit(accounts)
    writer.save()
    backend.remove_user_from_group("team", "demo")
    backend.delete_user("demo")
    writer.save()
    restored = {a: {p: IAMBackend(p, a) for p in partitions} for a, partitions in accounts.items()}
    IamPersistence(snapshot).visit(restored)
    for account, partitions in restored.items():
        iam = partitions[backend.region_name]
        if account == backend.account_id:
            assert not iam.users and not iam.get_group("team").users
        else:
            assert iam.get_user("demo").path == "/other/"
            assert not iam.groups and not iam.roles


def test_disabled_persistence_skips_iam_snapshot(monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.iam import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda service: pytest.fail("unexpected snapshot")
    )
    providers.iam.factory().create_service()


def test_iam_deferred_save_freezes_membership(backend, tmp_path):
    from localstack.state.persistence import DeferredSnapshot

    snapshot = DeferredSnapshot(tmp_path / "iam" / "state.json", "MANUAL", 0)
    writer = IamPersistence(snapshot)
    writer.visit({backend.account_id: {backend.region_name: backend}})
    writer.save()
    backend.remove_user_from_group("team", "demo")
    assert not snapshot.path.exists()
    snapshot.flush()
    state = snapshot.load()[backend.account_id][backend.region_name]
    assert state["groups"][0]["users"] == ["demo"]
