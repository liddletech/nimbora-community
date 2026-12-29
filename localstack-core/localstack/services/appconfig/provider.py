"""Hosted AppConfig resources and immediate configuration delivery."""

import base64
import secrets
from datetime import UTC, datetime
from threading import RLock
from time import monotonic, time

from botocore import xform_name

from localstack.aws.api import CommonServiceException, RequestContext
from localstack.services.stores import AccountRegionBundle, BaseStore, LocalAttribute
from localstack.utils.aws.arns import get_partition
from localstack.utils.strings import short_uid

MUTATIONS = {
    "CreateApplication",
    "UpdateApplication",
    "DeleteApplication",
    "CreateEnvironment",
    "UpdateEnvironment",
    "DeleteEnvironment",
    "CreateConfigurationProfile",
    "UpdateConfigurationProfile",
    "DeleteConfigurationProfile",
    "CreateHostedConfigurationVersion",
    "DeleteHostedConfigurationVersion",
    "StartDeployment",
    "TagResource",
    "UntagResource",
}
OPERATIONS = MUTATIONS | {
    "GetApplication",
    "ListApplications",
    "GetEnvironment",
    "ListEnvironments",
    "GetConfigurationProfile",
    "ListConfigurationProfiles",
    "GetHostedConfigurationVersion",
    "ListHostedConfigurationVersions",
    "GetDeployment",
    "ListDeployments",
    "GetConfiguration",
    "ListTagsForResource",
}
DATA_OPERATIONS = {"StartConfigurationSession", "GetLatestConfiguration"}


def empty_state() -> dict:
    return {"applications": {}, "environments": {}, "profiles": {}}


class AppConfigStore(BaseStore):
    data: dict = LocalAttribute(default=empty_state)
    sessions: dict = LocalAttribute(default=dict)
    lock: RLock = LocalAttribute(default=RLock)


stores = AccountRegionBundle("appconfig", AppConfigStore)


def dispatch(context: RequestContext, request: dict) -> dict:
    if context.operation.name in DATA_OPERATIONS:
        # The first request after a restart can be a configuration poll.
        from localstack.services.plugins import SERVICE_PLUGINS

        SERVICE_PLUGINS.require("appconfig")
    store = stores[context.account_id][context.region]
    with store.lock:
        registry = Registry(store, context.account_id, context.region)
        return getattr(registry, xform_name(context.operation.name))(**request)


def invalid(message: str):
    raise CommonServiceException("BadRequestException", message)


def conflict(message: str):
    raise CommonServiceException("ConflictException", message, status_code=409)


def missing():
    raise CommonServiceException(
        "ResourceNotFoundException", "AppConfig resource not found", status_code=404
    )


def require(mapping: dict, key: str, app: str | None = None) -> dict:
    item = mapping.get(key)
    if not item or (app is not None and item["ApplicationId"] != app):
        missing()
    return item


def page(items: list, options: dict) -> dict:
    token = options.get("NextToken", "0")
    limit = options.get("MaxResults", 50)
    if not token.isdecimal() or len(token) > 12 or limit < 1:
        invalid("Invalid page parameters")
    start = int(token)
    end = start + limit
    result = {"Items": items[start:end]}
    if end < len(items):
        result["NextToken"] = str(end)
    return result


def public(item: dict) -> dict:
    return {k: v for k, v in item.items() if k[0].isupper()}


def version_response(version: dict) -> dict:
    return {**version, "Content": base64.b64decode(version["Content"])}


def deployment_response(item: dict) -> dict:
    result = public(item)
    result["StartedAt"] = result["CompletedAt"] = datetime.fromtimestamp(item["created"], UTC)
    return result


def active(environment: dict, profile: str) -> dict | None:
    return max(
        (d for d in environment["deployments"].values() if d["ConfigurationProfileId"] == profile),
        key=lambda d: d["DeploymentNumber"],
        default=None,
    )


class Registry:
    def __init__(self, store: AppConfigStore, account: str, region: str):
        self.store = store
        self.account = account
        self.region = region
        self.apps = store.data["applications"]
        self.envs = store.data["environments"]
        self.profiles = store.data["profiles"]

    def _create(
        self, collection: dict, name: str, description: str | None, tags: dict | None, **fields
    ) -> dict:
        if any(
            i["Name"] == name and i.get("ApplicationId") == fields.get("ApplicationId")
            for i in collection.values()
        ):
            conflict("Name already exists")
        uid = short_uid()[:7]
        while uid in collection:
            uid = short_uid()[:7]
        item = {"Name": name, "Id": uid, "tags": tags or {}, **fields}
        if description is not None:
            item["Description"] = description
        collection[uid] = item
        return public(item)

    def _update(self, collection: dict, uid: str, app: str | None, changes: dict) -> dict:
        item = require(collection, uid, app)
        if changes.keys() - {"Name", "Description"}:
            invalid("Only name and description updates are supported")
        if any(
            other["Name"] == changes.get("Name")
            and other.get("ApplicationId") == app
            and other["Id"] != uid
            for other in collection.values()
        ):
            conflict("Name already exists")
        item.update(changes)
        return public(item)

    def create_application(self, Name, Description=None, Tags=None):
        return self._create(self.apps, Name, Description, Tags)

    def list_applications(self, **params):
        return page([public(i) for i in self.apps.values()], params)

    def get_application(self, ApplicationId):
        return public(require(self.apps, ApplicationId))

    def update_application(self, ApplicationId, **changes):
        return self._update(self.apps, ApplicationId, None, changes)

    def delete_application(self, ApplicationId):
        require(self.apps, ApplicationId)
        if any(
            i["ApplicationId"] == ApplicationId
            for group in (self.envs, self.profiles)
            for i in group.values()
        ):
            conflict("Remove environments and profiles first")
        del self.apps[ApplicationId]
        return {}

    def create_environment(self, ApplicationId, Name, Description=None, Tags=None, Monitors=None):
        require(self.apps, ApplicationId)
        if Monitors:
            invalid("Environment monitors are unsupported")
        return self._create(
            self.envs,
            Name,
            Description,
            Tags,
            ApplicationId=ApplicationId,
            State="READY_FOR_DEPLOYMENT",
            deployments={},
        )

    def get_environment(self, ApplicationId, EnvironmentId):
        return public(require(self.envs, EnvironmentId, ApplicationId))

    def list_environments(self, ApplicationId, **params):
        require(self.apps, ApplicationId)
        return page(
            [public(i) for i in self.envs.values() if i["ApplicationId"] == ApplicationId], params
        )

    def update_environment(self, ApplicationId, EnvironmentId, **changes):
        return self._update(self.envs, EnvironmentId, ApplicationId, changes)

    def delete_environment(self, ApplicationId, EnvironmentId, DeletionProtectionCheck=None):
        require(self.envs, EnvironmentId, ApplicationId)
        if DeletionProtectionCheck == "APPLY":
            invalid("Deletion protection is unsupported")
        del self.envs[EnvironmentId]
        return {}

    def create_configuration_profile(
        self,
        ApplicationId,
        Name,
        LocationUri,
        Description=None,
        Tags=None,
        Type="AWS.Freeform",
        **options,
    ):
        require(self.apps, ApplicationId)
        if LocationUri != "hosted" or Type != "AWS.Freeform" or any(options.values()):
            invalid("Only hosted freeform configuration without validators or KMS is supported")
        return self._create(
            self.profiles,
            Name,
            Description,
            Tags,
            ApplicationId=ApplicationId,
            LocationUri=LocationUri,
            Type=Type,
            versions={},
            latest=0,
        )

    def get_configuration_profile(self, ApplicationId, ConfigurationProfileId):
        return public(require(self.profiles, ConfigurationProfileId, ApplicationId))

    def list_configuration_profiles(self, ApplicationId, Type=None, **params):
        require(self.apps, ApplicationId)
        return page(
            [
                public(i)
                for i in self.profiles.values()
                if i["ApplicationId"] == ApplicationId and (not Type or i["Type"] == Type)
            ],
            params,
        )

    def update_configuration_profile(self, ApplicationId, ConfigurationProfileId, **changes):
        return self._update(self.profiles, ConfigurationProfileId, ApplicationId, changes)

    def delete_configuration_profile(
        self, ApplicationId, ConfigurationProfileId, DeletionProtectionCheck=None
    ):
        require(self.profiles, ConfigurationProfileId, ApplicationId)
        if DeletionProtectionCheck == "APPLY":
            invalid("Deletion protection is unsupported")
        if any(active(e, ConfigurationProfileId) for e in self.envs.values()):
            conflict("Remove environments using this profile first")
        del self.profiles[ConfigurationProfileId]
        return {}

    def create_hosted_configuration_version(
        self,
        ApplicationId,
        ConfigurationProfileId,
        Content,
        ContentType,
        LatestVersionNumber=None,
        VersionLabel=None,
        Description=None,
    ):
        profile = require(self.profiles, ConfigurationProfileId, ApplicationId)
        if LatestVersionNumber is not None and LatestVersionNumber != profile["latest"]:
            conflict("Latest version number has changed")
        versions = profile["versions"]
        if VersionLabel and (
            VersionLabel.isdecimal()
            or any(v.get("VersionLabel") == VersionLabel for v in versions.values())
        ):
            invalid("Version label must be unique and nonnumeric")
        number = profile["latest"] + 1
        content = Content.read() if hasattr(Content, "read") else Content
        item = {
            "ApplicationId": ApplicationId,
            "ConfigurationProfileId": ConfigurationProfileId,
            "VersionNumber": number,
            "ContentType": ContentType,
            "Content": base64.b64encode(content).decode("ascii"),
        }
        if VersionLabel:
            item["VersionLabel"] = VersionLabel
        if Description is not None:
            item["Description"] = Description
        versions[str(number)] = item
        profile["latest"] = number
        return version_response(item)

    def get_hosted_configuration_version(
        self, ApplicationId, ConfigurationProfileId, VersionNumber
    ):
        profile = require(self.profiles, ConfigurationProfileId, ApplicationId)
        return version_response(require(profile["versions"], str(VersionNumber)))

    def list_hosted_configuration_versions(
        self, ApplicationId, ConfigurationProfileId, VersionLabel=None, **params
    ):
        profile = require(self.profiles, ConfigurationProfileId, ApplicationId)
        items = sorted(profile["versions"].values(), key=lambda i: i["VersionNumber"], reverse=True)
        return page(
            [
                {k: v for k, v in i.items() if k != "Content"}
                for i in items
                if VersionLabel is None or i.get("VersionLabel") == VersionLabel
            ],
            params,
        )

    def delete_hosted_configuration_version(
        self, ApplicationId, ConfigurationProfileId, VersionNumber
    ):
        profile = require(self.profiles, ConfigurationProfileId, ApplicationId)
        require(profile["versions"], str(VersionNumber))
        for env in self.envs.values():
            deployment = active(env, ConfigurationProfileId)
            if deployment and deployment["ConfigurationVersion"] == str(VersionNumber):
                conflict("Version is currently deployed")
        del profile["versions"][str(VersionNumber)]
        return {}

    def start_deployment(
        self,
        ApplicationId,
        EnvironmentId,
        ConfigurationProfileId,
        ConfigurationVersion,
        DeploymentStrategyId,
        Description=None,
        Tags=None,
        **options,
    ):
        env = require(self.envs, EnvironmentId, ApplicationId)
        profile = require(self.profiles, ConfigurationProfileId, ApplicationId)
        if DeploymentStrategyId != "AppConfig.AllAtOnce" or options:
            invalid("Only AppConfig.AllAtOnce without extensions or KMS is supported")
        version = next(
            (
                v
                for n, v in profile["versions"].items()
                if ConfigurationVersion in (n, v.get("VersionLabel"))
            ),
            None,
        )
        if not version:
            missing()
        deployments = env["deployments"]
        number = len(deployments) + 1
        item = {
            "ApplicationId": ApplicationId,
            "EnvironmentId": EnvironmentId,
            "ConfigurationProfileId": ConfigurationProfileId,
            "ConfigurationVersion": str(version["VersionNumber"]),
            "DeploymentStrategyId": DeploymentStrategyId,
            "DeploymentNumber": number,
            "ConfigurationName": profile["Name"],
            "ConfigurationLocationUri": "hosted",
            "State": "COMPLETE",
            "PercentageComplete": 100.0,
            "GrowthFactor": 100.0,
            "GrowthType": "LINEAR",
            "FinalBakeTimeInMinutes": 0,
            "DeploymentDurationInMinutes": 0,
            "created": time(),
            "tags": Tags or {},
        }
        if Description is not None:
            item["Description"] = Description
        if "VersionLabel" in version:
            item["VersionLabel"] = version["VersionLabel"]
        deployments[str(number)] = item
        return deployment_response(item)

    def get_deployment(self, ApplicationId, EnvironmentId, DeploymentNumber):
        env = require(self.envs, EnvironmentId, ApplicationId)
        return deployment_response(require(env["deployments"], str(DeploymentNumber)))

    def list_deployments(self, ApplicationId, EnvironmentId, **params):
        env = require(self.envs, EnvironmentId, ApplicationId)
        items = sorted(
            env["deployments"].values(), key=lambda d: d["DeploymentNumber"], reverse=True
        )
        return page([deployment_response(i) for i in items], params)

    def _tags(self, arn):
        prefix = (
            f"arn:{get_partition(self.region)}:appconfig:{self.region}:{self.account}:application/"
        )
        if not arn.startswith(prefix):
            missing()
        match arn[len(prefix) :].split("/"):
            case [app]:
                item = require(self.apps, app)
            case [app, "environment", env]:
                item = require(self.envs, env, app)
            case [app, "configurationprofile", profile]:
                item = require(self.profiles, profile, app)
            case [app, "environment", env, "deployment", number]:
                item = require(require(self.envs, env, app)["deployments"], number)
            case _:
                missing()
        return item["tags"]

    def tag_resource(self, ResourceArn, Tags):
        self._tags(ResourceArn).update(Tags)
        return {}

    def untag_resource(self, ResourceArn, TagKeys):
        tags = self._tags(ResourceArn)
        for key in TagKeys:
            tags.pop(key, None)
        return {}

    def list_tags_for_resource(self, ResourceArn):
        return {"Tags": self._tags(ResourceArn).copy()}

    def _resolve(self, application, environment, profile):
        def find(items, key, app=None):
            candidates = [i for i in items.values() if app is None or i["ApplicationId"] == app]
            for field in ("Id", "Name"):
                for item in candidates:
                    if item[field] == key:
                        return item["Id"]
            missing()

        app = find(self.apps, application)
        return find(self.envs, environment, app), find(self.profiles, profile, app)

    def _current(self, env, profile):
        deployment = active(require(self.envs, env), profile)
        if not deployment:
            missing()
        return require(
            require(self.profiles, profile)["versions"], deployment["ConfigurationVersion"]
        )

    def get_configuration(
        self, Application, Environment, Configuration, ClientId, ClientConfigurationVersion=None
    ):
        item = self._current(*self._resolve(Application, Environment, Configuration))
        number = str(item["VersionNumber"])
        return {
            "ConfigurationVersion": number,
            "ContentType": item["ContentType"],
            "Content": b""
            if number == ClientConfigurationVersion
            else base64.b64decode(item["Content"]),
        }

    def _token(self, env, profile, interval, version):
        sessions = self.store.sessions
        now = monotonic()
        while sessions and next(iter(sessions.values()))[-1] <= now:
            sessions.pop(next(iter(sessions)))
        token = secrets.token_urlsafe(32)
        sessions[token] = (env, profile, interval, version, now + 86400)
        return token

    def start_configuration_session(
        self,
        ApplicationIdentifier,
        EnvironmentIdentifier,
        ConfigurationProfileIdentifier,
        RequiredMinimumPollIntervalInSeconds=60,
    ):
        env, profile = self._resolve(
            ApplicationIdentifier, EnvironmentIdentifier, ConfigurationProfileIdentifier
        )
        self._current(env, profile)
        return {
            "InitialConfigurationToken": self._token(
                env, profile, RequiredMinimumPollIntervalInSeconds, None
            )
        }

    def get_latest_configuration(self, ConfigurationToken):
        session = self.store.sessions.pop(ConfigurationToken, None)
        if not session or session[-1] <= monotonic():
            invalid("Invalid or expired configuration token")
        env, profile, interval, previous, _ = session
        item = self._current(env, profile)
        number = item["VersionNumber"]
        result = {
            "NextPollConfigurationToken": self._token(env, profile, interval, number),
            "NextPollIntervalInSeconds": interval,
            "ContentType": item["ContentType"],
            "Configuration": b"" if previous == number else base64.b64decode(item["Content"]),
        }
        if "VersionLabel" in item:
            result["VersionLabel"] = item["VersionLabel"]
        return result
