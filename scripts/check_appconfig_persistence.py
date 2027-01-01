"""Verify hosted AppConfig delivery against the offline container gateway."""

import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
account = str(uuid5(NAMESPACE_DNS, "appconfig.example.test").int)[:12]
session = boto3.Session(aws_access_key_id=account, aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("appconfig") if r.startswith("eu-")]
region = regions[0]
endpoint = "http://localhost:4566"
control = session.client("appconfig", region_name=region, endpoint_url=endpoint)
data = session.client("appconfigdata", region_name=region, endpoint_url=endpoint)
identifiers = {
    "ApplicationIdentifier": "billing",
    "EnvironmentIdentifier": "test",
    "ConfigurationProfileIdentifier": "limits",
}
first = b'{"limit":10}'
second = b"\x00\xffbinary"
tags = {"team": "qa"}


def deploy(app, env, profile, version):
    result = control.start_deployment(
        ApplicationId=app,
        EnvironmentId=env,
        ConfigurationProfileId=profile,
        DeploymentStrategyId="AppConfig.AllAtOnce",
        ConfigurationVersion=version,
    )
    assert result["State"] == "COMPLETE"
    return result["DeploymentNumber"]


def poll(token, expected):
    response = data.get_latest_configuration(ConfigurationToken=token)
    assert response["Configuration"].read() == expected
    return response["NextPollConfigurationToken"]


if phase == "upgrade":
    app = control.create_application(Name="billing", Tags=tags)["Id"]
    env = control.create_environment(ApplicationId=app, Name="test")["Id"]
    profile = control.create_configuration_profile(
        ApplicationId=app, Name="limits", LocationUri="hosted"
    )["Id"]
    for number, (value, label, media) in enumerate(
        ((first, "first", "application/json"), (second, "second", "application/octet-stream")), 1
    ):
        response = control.create_hosted_configuration_version(
            ApplicationId=app,
            ConfigurationProfileId=profile,
            Content=value,
            ContentType=media,
            VersionLabel=label,
        )
        assert response["Content"].read() == value and response["VersionNumber"] == number
    assert deploy(app, env, profile, "first") == 1

if phase == "deleted":
    assert not control.list_applications()["Items"]
else:
    # Exercise data-plane-first startup without a control API call after recovery.
    session_info = data.start_configuration_session(**identifiers)
    token = poll(session_info["InitialConfigurationToken"], second if phase == "restart" else first)
    token = poll(token, b"")
    (application,) = control.list_applications()["Items"]
    app = application["Id"]
    (environment,) = control.list_environments(ApplicationId=app)["Items"]
    env = environment["Id"]
    (definition,) = control.list_configuration_profiles(ApplicationId=app)["Items"]
    profile = definition["Id"]
    args = {"ApplicationId": app, "ConfigurationProfileId": profile}
    arn = f"arn:{session.get_partition_for_region(region)}:appconfig:{region}:{account}:application/{app}"
    assert control.list_tags_for_resource(ResourceArn=arn)["Tags"] == tags
    assert (
        control.get_hosted_configuration_version(**args, VersionNumber=2)["Content"].read()
        == second
    )
    assert [
        v["VersionNumber"] for v in control.list_hosted_configuration_versions(**args)["Items"]
    ] == [2, 1]
    deployment = control.get_deployment(ApplicationId=app, EnvironmentId=env, DeploymentNumber=1)
    assert deployment["ConfigurationVersion"] == "1" and deployment["State"] == "COMPLETE"
    if phase == "recover":
        assert deploy(app, env, profile, "2") == 2
        poll(token, second)
        control.update_environment(ApplicationId=app, EnvironmentId=env, Description="updated")
    if phase == "restart":
        assert environment["Description"] == "updated"
        control.delete_environment(ApplicationId=app, EnvironmentId=env)
        control.delete_hosted_configuration_version(**args, VersionNumber=2)
        response = control.create_hosted_configuration_version(
            **args, Content=first, ContentType="application/json"
        )
        assert response["VersionNumber"] == 3
        control.delete_configuration_profile(**args)
        control.delete_application(ApplicationId=app)

other = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
for owner, r in ((session, regions[1]), (other, region)):
    assert not owner.client("appconfig", region_name=r, endpoint_url=endpoint).list_applications()[
        "Items"
    ]
print("PASS AppConfig hosted versions, deployments, fresh sessions and isolation", phase)
