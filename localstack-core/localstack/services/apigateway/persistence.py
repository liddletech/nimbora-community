"""Persist REST API configuration and frozen deployments separately."""

from datetime import datetime
from pathlib import Path
from typing import Any

from moto.apigateway import models as moto

from localstack import config
from localstack.services.apigateway.models import (
    ApiGatewayStore,
    MergedRestApi,
    RestApiContainer,
    RestApiDeployment,
    apigateway_stores,
)
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot

# Only these data models may be reconstructed. User dictionaries are never type tags.
_MODELS = {
    cls.__name__: cls
    for cls in (
        moto.RestAPI,
        moto.Resource,
        moto.Method,
        moto.MethodResponse,
        moto.Integration,
        moto.IntegrationResponse,
        moto.Stage,
        moto.Deployment,
        moto.Model,
        moto.Authorizer,
        moto.GatewayResponse,
        moto.RequestValidator,
        RestApiContainer,
        RestApiDeployment,
        MergedRestApi,
    )
}


def encode(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: encode(item) for key, item in value.items()}
    if isinstance(value, list):
        return ["list", [encode(item) for item in value]]
    if isinstance(value, datetime):
        return ["datetime", value.isoformat()]
    if isinstance(value, set):
        return ["set", [encode(item) for item in value]]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    cls = type(value)
    if _MODELS.get(cls.__name__) is not cls:
        raise ValueError(f"Unsupported API Gateway model {cls.__name__}")
    fields = vars(value).copy()
    if isinstance(value, moto.Resource):
        fields.pop("integration_parsers", None)
    if isinstance(value, moto.RestAPI):
        fields.pop("default", None)
    return [cls.__name__, encode(fields)]


def decode(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: decode(item) for key, item in value.items()}
    if not isinstance(value, list):
        return value
    kind, payload = value
    if kind == "datetime":
        return datetime.fromisoformat(payload)
    if kind == "list":
        return [decode(item) for item in payload]
    if kind == "set":
        return {decode(item) for item in payload}
    cls = _MODELS[kind]
    fields = decode(payload)
    if cls is moto.Resource:
        # Recreate runtime parsers without calling any integrations.
        obj = moto.Resource(
            fields["id"],
            fields["account_id"],
            fields["region_name"],
            fields["api_id"],
            fields["path_part"],
            fields["parent_id"],
        )
    else:
        obj = object.__new__(cls)
    vars(obj).update(fields)
    if isinstance(obj, moto.RestAPI):
        obj.default = obj.resources[obj.root_resource_id]
    return obj


def dump_store(store: ApiGatewayStore) -> dict:
    backend = moto.apigateway_backends[store._account_id][store._region_name]
    if not backend.apis:
        return {}
    ids = {key.lower() for key in backend.apis}
    return encode(
        {
            "apis": backend.apis,
            "containers": {
                key: store.rest_apis[key] for key in backend.apis if key in store.rest_apis
            },
            "deployments": {
                key: store.internal_deployments[key]
                for key in ids
                if key in store.internal_deployments
            },
            "active": {
                key: store.active_deployments[key] for key in ids if key in store.active_deployments
            },
            "tags": {
                arn: tags
                for arn, tags in store.TAGS.items()
                if arn.partition("/restapis/")[2].split("/")[0] in backend.apis
            },
        }
    )


def load_store(store: ApiGatewayStore, state: dict) -> None:
    data = decode(state)
    moto.apigateway_backends[store._account_id][store._region_name].apis.update(data["apis"])
    store.rest_apis.update(data["containers"])
    store.internal_deployments.update(data["deployments"])
    store.active_deployments.update(data["active"])
    store.TAGS.update(data["tags"])


def enable_persistence(service: Service) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "apigateway" / "state.json"),
        apigateway_stores,
        dump_store,
        load_store,
    )
    state.load()
    table = service.skeleton.dispatch_table
    operations = {
        name
        for name in table
        if name.startswith(("Create", "Put", "Update", "Delete", "Import", "Tag", "Untag"))
    }
    persist_mutations(table, operations, state.save)
