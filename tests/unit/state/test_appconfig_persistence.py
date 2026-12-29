import json

import pytest

from localstack.aws.api import CommonServiceException
from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def deployed(state_account_id, state_region_name):
    from localstack.services.appconfig.provider import AppConfigStore, Registry

    store = AppConfigStore()
    registry = Registry(store, state_account_id, state_region_name)
    app = registry.create_application(Name="billing", Tags={"team": "qa"})["Id"]
    env = registry.create_environment(ApplicationId=app, Name="test")["Id"]
    profile = registry.create_configuration_profile(
        ApplicationId=app, Name="limits", LocationUri="hosted"
    )["Id"]
    for label in ("first", "second"):
        registry.create_hosted_configuration_version(
            ApplicationId=app,
            ConfigurationProfileId=profile,
            Content=b"\x00\xff" + label.encode(),
            ContentType="application/octet-stream",
            VersionLabel=label,
        )
    registry.start_deployment(
        ApplicationId=app,
        EnvironmentId=env,
        ConfigurationProfileId=profile,
        DeploymentStrategyId="AppConfig.AllAtOnce",
        ConfigurationVersion="first",
    )
    return registry, app, env, profile


def test_deployed_version_and_fresh_session(deployed):
    from localstack.services.appconfig.persistence import load_store
    from localstack.services.appconfig.provider import AppConfigStore, Registry

    original, app, env, profile = deployed
    store = AppConfigStore()
    load_store(store, json.loads(json.dumps(original.store.data)))
    registry = Registry(store, original.account, original.region)
    session = registry.start_configuration_session(
        ApplicationIdentifier="billing",
        EnvironmentIdentifier=env,
        ConfigurationProfileIdentifier="limits",
    )
    token = session["InitialConfigurationToken"]
    result = registry.get_latest_configuration(ConfigurationToken=token)
    assert result["Configuration"] == b"\x00\xfffirst"
    with pytest.raises(CommonServiceException):
        registry.get_latest_configuration(ConfigurationToken=token)
    result = registry.get_latest_configuration(
        ConfigurationToken=result["NextPollConfigurationToken"]
    )
    assert result["Configuration"] == b""
    registry.start_deployment(
        ApplicationId=app,
        EnvironmentId=env,
        ConfigurationProfileId=profile,
        DeploymentStrategyId="AppConfig.AllAtOnce",
        ConfigurationVersion="2",
    )
    assert (
        registry.get_latest_configuration(ConfigurationToken=result["NextPollConfigurationToken"])[
            "Configuration"
        ]
        == b"\x00\xffsecond"
    )


@pytest.mark.parametrize("broken", ["content", "profile", "version", "counter"])
def test_invalid_appconfig_snapshot(deployed, broken):
    from localstack.services.appconfig.persistence import load_store
    from localstack.services.appconfig.provider import AppConfigStore

    registry, app, env, profile = deployed
    data = json.loads(json.dumps(registry.store.data))
    if broken == "content":
        data["profiles"][profile]["versions"]["1"]["Content"] = "!"
    elif broken == "profile":
        data["profiles"].clear()
    elif broken == "counter":
        data["profiles"][profile]["latest"] = 0
    else:
        data["environments"][env]["deployments"]["1"]["ConfigurationVersion"] = "99"
    store = AppConfigStore()
    with pytest.raises(SnapshotCorrupt):
        load_store(store, data)
    assert not store.data["applications"]


def test_appconfig_version_guards(deployed):
    registry, app, env, profile = deployed
    params = {"ApplicationId": app, "ConfigurationProfileId": profile}
    with pytest.raises(CommonServiceException) as exc:
        registry.delete_hosted_configuration_version(**params, VersionNumber=1)
    assert exc.value.code == "ConflictException"
    with pytest.raises(CommonServiceException):
        registry.create_hosted_configuration_version(
            **params, Content=b"stale", ContentType="text/plain", LatestVersionNumber=1
        )
    assert (
        registry.get_deployment(ApplicationId=app, EnvironmentId=env, DeploymentNumber=1)[
            "ConfigurationVersion"
        ]
        == "1"
    )
    assert len(registry.list_hosted_configuration_versions(**params)["Items"]) == 2


def test_appconfig_encrypted_backup(deployed, tmp_path, monkeypatch):
    import os

    from localstack.state.backup import backup, restore
    from localstack.state.snapshot_io import JsonSnapshot

    registry, app, env, profile = deployed
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    token = registry.start_configuration_session(
        ApplicationIdentifier=app, EnvironmentIdentifier=env, ConfigurationProfileIdentifier=profile
    )["InitialConfigurationToken"]
    data = {registry.account: {registry.region: registry.store.data}}
    assert token not in json.dumps(data)
    snapshot = JsonSnapshot(tmp_path / "source/appconfig/state.json")
    snapshot.save(data)
    for path in (snapshot.path, snapshot.mirror):
        assert b"billing" not in path.read_bytes()
    backup(tmp_path / "source", tmp_path / "copy", strict=True)
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    assert JsonSnapshot(tmp_path / "restored/appconfig/state.json").load() == data


def test_appconfig_tag_scope_and_restore(deployed):
    from localstack.services.appconfig.persistence import load_store
    from localstack.services.appconfig.provider import AppConfigStore, Registry
    from localstack.utils.aws.arns import get_partition

    registry, app, env, profile = deployed
    prefix = f"arn:{get_partition(registry.region)}:appconfig:{registry.region}:{registry.account}:application/{app}"
    resources = [
        prefix,
        prefix + f"/configurationprofile/{profile}",
        prefix + f"/environment/{env}",
        prefix + f"/environment/{env}/deployment/1",
    ]
    for index, arn in enumerate(resources):
        registry.tag_resource(ResourceArn=arn, Tags={"resource": str(index)})
        registry.untag_resource(ResourceArn=arn, TagKeys=["team"])
    store = AppConfigStore()
    load_store(store, json.loads(json.dumps(registry.store.data)))
    restored = Registry(store, registry.account, registry.region)
    for index, arn in enumerate(resources):
        assert restored.list_tags_for_resource(ResourceArn=arn)["Tags"] == {"resource": str(index)}
    with pytest.raises(CommonServiceException) as exc:
        restored.list_tags_for_resource(ResourceArn=prefix.replace(registry.account, "other"))
    assert exc.value.code == "ResourceNotFoundException"


def test_appconfig_expiry_and_restart(deployed, monkeypatch):
    from localstack.services.appconfig import provider
    from localstack.services.appconfig.persistence import load_store

    registry, app, env, profile = deployed
    identifiers = {
        "ApplicationIdentifier": app,
        "EnvironmentIdentifier": env,
        "ConfigurationProfileIdentifier": profile,
    }
    token = registry.start_configuration_session(**identifiers)["InitialConfigurationToken"]
    now = provider.monotonic()
    monkeypatch.setattr(provider, "monotonic", lambda: now + 86401)
    with pytest.raises(CommonServiceException):
        registry.get_latest_configuration(ConfigurationToken=token)
    token = registry.start_configuration_session(**identifiers)["InitialConfigurationToken"]
    load_store(registry.store, json.loads(json.dumps(registry.store.data)))
    with pytest.raises(CommonServiceException):
        registry.get_latest_configuration(ConfigurationToken=token)


def test_appconfig_undeployed_version_is_not_served(deployed):
    registry, app, env, profile = deployed
    request = {"Application": app, "Environment": env, "Configuration": profile, "ClientId": "test"}
    result = registry.get_configuration(**request)
    assert result["Content"] == b"\x00\xfffirst"
    assert registry.get_configuration(**request, ClientConfigurationVersion="1")["Content"] == b""
    with pytest.raises(CommonServiceException):
        registry.start_deployment(
            ApplicationId=app,
            EnvironmentId=env,
            ConfigurationProfileId=profile,
            DeploymentStrategyId="gradual",
            ConfigurationVersion="2",
        )
    assert registry.get_configuration(**request) == result
