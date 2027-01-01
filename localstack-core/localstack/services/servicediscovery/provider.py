"""AWS Cloud Map HTTP namespaces and API discovery."""

from datetime import UTC, datetime
from threading import RLock
from time import time

from botocore import xform_name

from localstack.aws.api import CommonServiceException, RequestContext
from localstack.services.stores import AccountRegionBundle, BaseStore, LocalAttribute
from localstack.utils.aws.arns import get_partition
from localstack.utils.strings import short_uid

MUTATIONS = {
    "CreateHttpNamespace",
    "UpdateHttpNamespace",
    "DeleteNamespace",
    "CreateService",
    "UpdateService",
    "DeleteService",
    "RegisterInstance",
    "DeregisterInstance",
    "UpdateInstanceCustomHealthStatus",
    "TagResource",
    "UntagResource",
}
OPERATIONS = MUTATIONS | {
    "GetNamespace",
    "ListNamespaces",
    "GetService",
    "ListServices",
    "GetOperation",
    "ListOperations",
    "GetInstance",
    "ListInstances",
    "GetInstancesHealthStatus",
    "DiscoverInstances",
    "DiscoverInstancesRevision",
    "ListTagsForResource",
}
HEALTH = {"HEALTHY", "UNHEALTHY"}


def empty_state() -> dict:
    return {"namespaces": {}, "services": {}, "operations": {}}


class DiscoveryStore(BaseStore):
    data: dict = LocalAttribute(default=empty_state)
    lock: RLock = LocalAttribute(default=RLock)


stores = AccountRegionBundle("servicediscovery", DiscoveryStore)


def dispatch(context: RequestContext, request: dict) -> dict:
    if request.get("OwnerAccount", context.account_id) != context.account_id:
        raise CommonServiceException("InvalidInput", "Cross-account discovery is unsupported")
    store = stores[context.account_id][context.region]
    with store.lock:
        registry = Registry(context.account_id, context.region, store.data)
        return getattr(registry, xform_name(context.operation.name))(**request)


def page(key: str, values: list, params: dict) -> dict:
    token = params.get("NextToken", "0")
    limit = params.get("MaxResults", 100)
    if not token.isdecimal() or len(token) > 12 or limit < 1:
        raise CommonServiceException("InvalidInput", "Invalid page parameters")
    start = int(token)
    end = start + limit
    result = {key: values[start:end]}
    if end < len(values):
        result["NextToken"] = str(end)
    return result


def matches(fields: dict, filters: list) -> bool:
    for rule in filters:
        key = rule["Name"]
        condition = rule.get("Condition", "EQ")
        if key not in fields or condition not in ("EQ", "IN", "BETWEEN", "BEGINS_WITH"):
            raise CommonServiceException("InvalidInput", "Unsupported filter")
        values = rule["Values"]
        if condition == "BETWEEN":
            raise CommonServiceException("InvalidInput", "Date filters are unsupported")
        if condition == "BEGINS_WITH":
            if not fields[key].startswith(tuple(values)):
                return False
        elif fields[key] not in values:
            return False
    return True


def require(mapping: dict, key: str, kind: str) -> dict:
    if key not in mapping:
        raise CommonServiceException(kind + "NotFound", f"{kind} {key} not found")
    return mapping[key]


def tags(values: list) -> dict:
    return {entry["Key"]: entry["Value"] for entry in values}


class Registry:
    def __init__(self, account: str, region: str, data: dict | None = None):
        self.account = account
        self.region = region
        self.data = empty_state() if data is None else data
        self.namespaces = self.data["namespaces"]
        self.services = self.data["services"]
        self.operations = self.data["operations"]

    def _operation(self, kind: str, **targets) -> dict:
        uid = short_uid() + short_uid()
        self.operations[uid] = {"Type": kind, "Targets": targets, "created": time()}
        if len(self.operations) > 1000:
            oldest = min(self.operations, key=lambda k: self.operations[k]["created"])
            del self.operations[oldest]
        return {"OperationId": uid}

    def get_operation(self, OperationId, OwnerAccount=None):
        op = require(self.operations, OperationId, "Operation")
        created = datetime.fromtimestamp(op["created"], UTC)
        return {
            "Operation": {
                "Id": OperationId,
                "Type": op["Type"],
                "Status": "SUCCESS",
                "Targets": op["Targets"],
                "CreateDate": created,
                "UpdateDate": created,
                "OwnerAccount": self.account,
            }
        }

    def list_operations(self, Filters=(), **params):
        return page(
            "Operations",
            [
                {"Id": uid, "Status": "SUCCESS"}
                for uid, op in self.operations.items()
                if matches(
                    {
                        "TYPE": op["Type"],
                        "STATUS": "SUCCESS",
                        "NAMESPACE_ID": op["Targets"].get("NAMESPACE", ""),
                        "SERVICE_ID": op["Targets"].get("SERVICE", ""),
                    },
                    Filters,
                )
            ],
            params,
        )

    def _describe(self, uid: str, resource: dict, summary=False) -> dict:
        namespace = uid.startswith("ns-")
        kind = "namespace" if namespace else "service"
        result = {
            "Id": uid,
            "Arn": f"arn:{get_partition(self.region)}:servicediscovery:{self.region}:{self.account}:{kind}/{uid}",
            "Name": resource["name"],
            "Type": "HTTP",
            "CreateDate": datetime.fromtimestamp(resource["created"], UTC),
        }
        if resource["description"] is not None:
            result["Description"] = resource["description"]
        if not summary and resource["token"]:
            result["CreatorRequestId"] = resource["token"]
        if namespace:
            result["Properties"] = {"HttpProperties": {"HttpName": resource["name"]}}
            result["ServiceCount"] = sum(s["namespace"] == uid for s in self.services.values())
        else:
            if not summary:
                result["NamespaceId"] = resource["namespace"]
            result["InstanceCount"] = len(resource["instances"])
            if resource["custom"] is not None:
                result["HealthCheckCustomConfig"] = resource["custom"]
        return result

    def create_http_namespace(self, Name, CreatorRequestId=None, Description=None, Tags=()):
        for uid, ns in self.namespaces.items():
            if ns["name"] == Name:
                if (
                    CreatorRequestId
                    and ns["token"] == CreatorRequestId
                    and ns["operation"] in self.operations
                ):
                    return {"OperationId": ns["operation"]}
                raise CommonServiceException("NamespaceAlreadyExists", Name)
        uid = "ns-" + short_uid() + short_uid()
        result = self._operation("CREATE_NAMESPACE", NAMESPACE=uid)
        self.namespaces[uid] = {
            "name": Name,
            "created": time(),
            "description": Description,
            "token": CreatorRequestId,
            "tags": tags(Tags),
            "operation": result["OperationId"],
        }
        return result

    def get_namespace(self, Id):
        return {"Namespace": self._describe(Id, require(self.namespaces, Id, "Namespace"))}

    def list_namespaces(self, Filters=(), **params):
        return page(
            "Namespaces",
            [
                self._describe(uid, ns, True)
                for uid, ns in self.namespaces.items()
                if matches(
                    {
                        "NAME": ns["name"],
                        "HTTP_NAME": ns["name"],
                        "TYPE": "HTTP",
                        "RESOURCE_OWNER": "SELF",
                    },
                    Filters,
                )
            ],
            params,
        )

    def update_http_namespace(self, Id, Namespace, UpdaterRequestId=None):
        require(self.namespaces, Id, "Namespace")["description"] = Namespace["Description"]
        return self._operation("UPDATE_NAMESPACE", NAMESPACE=Id)

    def delete_namespace(self, Id):
        require(self.namespaces, Id, "Namespace")
        if any(s["namespace"] == Id for s in self.services.values()):
            raise CommonServiceException("ResourceInUse", "Namespace still contains services")
        del self.namespaces[Id]
        return self._operation("DELETE_NAMESPACE", NAMESPACE=Id)

    def create_service(
        self,
        Name,
        NamespaceId=None,
        CreatorRequestId=None,
        Description=None,
        Tags=(),
        HealthCheckCustomConfig=None,
        Type="HTTP",
        **extra,
    ):
        if extra or Type != "HTTP":
            raise CommonServiceException("InvalidInput", "Only HTTP discovery is supported")
        require(self.namespaces, NamespaceId, "Namespace")
        for uid, service in self.services.items():
            if service["namespace"] == NamespaceId and service["name"] == Name:
                if CreatorRequestId and service["token"] == CreatorRequestId:
                    return self.get_service(uid)
                raise CommonServiceException("ServiceAlreadyExists", Name)
        uid = "srv-" + short_uid() + short_uid()
        self.services[uid] = {
            "namespace": NamespaceId,
            "name": Name,
            "created": time(),
            "description": Description,
            "token": CreatorRequestId,
            "tags": tags(Tags),
            "custom": HealthCheckCustomConfig,
            "instances": {},
            "revision": 0,
        }
        return self.get_service(uid)

    def get_service(self, Id):
        return {"Service": self._describe(Id, require(self.services, Id, "Service"))}

    def list_services(self, Filters=(), **params):
        return page(
            "Services",
            [
                self._describe(uid, s, True)
                for uid, s in self.services.items()
                if matches({"NAMESPACE_ID": s["namespace"], "RESOURCE_OWNER": "SELF"}, Filters)
            ],
            params,
        )

    def update_service(self, Id, Service):
        service = require(self.services, Id, "Service")
        if set(Service) != {"Description"}:
            raise CommonServiceException("InvalidInput", "Only Description can be updated")
        service["description"] = Service["Description"]
        return self._operation("UPDATE_SERVICE", SERVICE=Id, NAMESPACE=service["namespace"])

    def delete_service(self, Id):
        if require(self.services, Id, "Service")["instances"]:
            raise CommonServiceException("ResourceInUse", "Service still contains instances")
        del self.services[Id]
        return {}

    def _tags(self, arn):
        uid = arn.rsplit("/", 1)[-1]
        resource = self.namespaces.get(uid) or self.services.get(uid)
        if not resource or self._describe(uid, resource)["Arn"] != arn:
            raise CommonServiceException("ResourceNotFoundException", arn)
        return resource["tags"]

    def tag_resource(self, ResourceARN, Tags):
        self._tags(ResourceARN).update(tags(Tags))
        return {}

    def untag_resource(self, ResourceARN, TagKeys):
        current = self._tags(ResourceARN)
        for key in TagKeys:
            current.pop(key, None)
        return {}

    def list_tags_for_resource(self, ResourceARN):
        return {"Tags": [{"Key": k, "Value": v} for k, v in self._tags(ResourceARN).items()]}

    def register_instance(self, ServiceId, InstanceId, Attributes, CreatorRequestId=None):
        service = require(self.services, ServiceId, "Service")
        previous = service["instances"].get(InstanceId, {})
        if (
            CreatorRequestId
            and previous.get("token") == CreatorRequestId
            and previous["operation"] in self.operations
        ):
            return {"OperationId": previous["operation"]}
        status = Attributes.get("AWS_INIT_HEALTH_STATUS", previous.get("health", "HEALTHY"))
        if status not in HEALTH:
            raise CommonServiceException("InvalidInput", "Invalid initial health status")
        result = self._operation(
            "REGISTER_INSTANCE",
            NAMESPACE=service["namespace"],
            SERVICE=ServiceId,
            INSTANCE=InstanceId,
        )
        service["instances"][InstanceId] = {
            "attributes": Attributes,
            "health": status,
            "token": CreatorRequestId,
            "operation": result["OperationId"],
        }
        service["revision"] += 1
        return result

    def deregister_instance(self, ServiceId, InstanceId):
        service = require(self.services, ServiceId, "Service")
        require(service["instances"], InstanceId, "Instance")
        del service["instances"][InstanceId]
        service["revision"] += 1
        return self._operation(
            "DEREGISTER_INSTANCE",
            NAMESPACE=service["namespace"],
            SERVICE=ServiceId,
            INSTANCE=InstanceId,
        )

    def get_instance(self, ServiceId, InstanceId):
        instance = require(
            require(self.services, ServiceId, "Service")["instances"], InstanceId, "Instance"
        )
        result = {"Id": InstanceId, "Attributes": instance["attributes"]}
        if instance["token"]:
            result["CreatorRequestId"] = instance["token"]
        return {"Instance": result}

    def list_instances(self, ServiceId, **params):
        instances = require(self.services, ServiceId, "Service")["instances"]
        return page(
            "Instances",
            [{"Id": uid, "Attributes": i["attributes"]} for uid, i in instances.items()],
            params,
        )

    def update_instance_custom_health_status(self, ServiceId, InstanceId, Status):
        service = require(self.services, ServiceId, "Service")
        if service["custom"] is None:
            raise CommonServiceException("CustomHealthNotFound", ServiceId)
        if Status not in HEALTH:
            raise CommonServiceException("InvalidInput", "Invalid health status")
        require(service["instances"], InstanceId, "Instance")["health"] = Status
        return {}

    def get_instances_health_status(self, ServiceId, Instances=None, **params):
        instances = require(self.services, ServiceId, "Service")["instances"]
        result = page(
            "Status",
            [
                (uid, i["health"])
                for uid, i in instances.items()
                if Instances is None or uid in Instances
            ],
            params,
        )
        result["Status"] = dict(result["Status"])
        return result

    def _find(self, namespace, name):
        ns = next((uid for uid, n in self.namespaces.items() if n["name"] == namespace), None)
        if ns is None:
            raise CommonServiceException("NamespaceNotFound", namespace)
        for service in self.services.values():
            if service["namespace"] == ns and service["name"] == name:
                return service
        raise CommonServiceException("ServiceNotFound", name)

    def discover_instances_revision(self, NamespaceName, ServiceName, OwnerAccount=None):
        return {"InstancesRevision": self._find(NamespaceName, ServiceName)["revision"]}

    def discover_instances(
        self,
        NamespaceName,
        ServiceName,
        HealthStatus="HEALTHY",
        QueryParameters=None,
        OptionalParameters=None,
        MaxResults=100,
        OwnerAccount=None,
    ):
        service = self._find(NamespaceName, ServiceName)
        if HealthStatus not in HEALTH | {"ALL", "HEALTHY_OR_ELSE_ALL"}:
            raise CommonServiceException("InvalidInput", "Invalid health status")
        results = [
            {
                "InstanceId": uid,
                "NamespaceName": NamespaceName,
                "ServiceName": ServiceName,
                "HealthStatus": item["health"],
                "Attributes": item["attributes"],
            }
            for uid, item in service["instances"].items()
            if (QueryParameters or {}).items() <= item["attributes"].items()
        ]
        if service["custom"] is None:
            HealthStatus = "ALL"
        if HealthStatus == "HEALTHY_OR_ELSE_ALL":
            results = [i for i in results if i["HealthStatus"] == "HEALTHY"] or results
        elif HealthStatus != "ALL":
            results = [i for i in results if i["HealthStatus"] == HealthStatus]
        if OptionalParameters:
            results = [
                i for i in results if OptionalParameters.items() <= i["Attributes"].items()
            ] or results
        return {"Instances": results[:MaxResults], "InstancesRevision": service["revision"]}
