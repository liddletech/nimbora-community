"""Parameter Store persistence for the Moto SSM backend."""

from pathlib import Path

from moto.core.base_backend import BackendDict
from moto.ssm.models import Parameter

from localstack import config
from localstack.services.plugins import Service
from localstack.state import StateVisitor
from localstack.state.persistence import JsonSnapshot, persist_mutations, service_snapshot

MUTATIONS = {
    "PutParameter",
    "DeleteParameter",
    "DeleteParameters",
    "LabelParameterVersion",
    "UnlabelParameterVersion",
    "AddTagsToResource",
    "RemoveTagsFromResource",
}


def serialize_parameter(parameter: Parameter) -> dict:
    return {
        "account_id": parameter.account_id,
        "name": parameter.name,
        "value": parameter.value,
        "parameter_type": parameter.parameter_type,
        "description": parameter.description,
        "allowed_pattern": parameter.allowed_pattern,
        "keyid": parameter.keyid,
        "last_modified_date": parameter.last_modified_date,
        "version": parameter.version,
        "data_type": parameter.data_type,
        "labels": parameter.labels,
        "tier": parameter.tier,
        "policies": parameter.policies,
    }


def restore_parameter(record: dict) -> Parameter:
    # Moto's constructor applies its SecureString encoding. Restore the stored value once.
    fields = record.copy()
    value = fields.pop("value")
    parameter = Parameter(value="", **fields)
    parameter.value = value
    return parameter


class ParameterStorePersistence(StateVisitor):
    def __init__(self, snapshot: JsonSnapshot):
        self.snapshot = snapshot

    def visit(self, state_container: BackendDict) -> None:
        self.backends = state_container
        state = self.snapshot.load()
        if state is None:
            return
        for account, regions in state.items():
            for region, data in regions.items():
                backend = self.backends[account][region]
                for name, history in data["parameters"].items():
                    backend._parameters[name] = [restore_parameter(item) for item in history]
                backend._resource_tags["Parameter"].update(data["tags"])

    def save(self) -> None:
        state = {}
        for account, regions in list(self.backends.items()):
            for region, backend in list(regions.items()):
                parameters = {
                    name: [serialize_parameter(parameter) for parameter in history]
                    for name, history in list(backend._parameters.items())
                    if history and not name.startswith(("/aws/service/", "/aws/reference/"))
                }
                if parameters:
                    state.setdefault(account, {})[region] = {
                        "parameters": parameters,
                        "tags": dict(backend._resource_tags.get("Parameter", {})),
                    }
        self.snapshot.save(state)


def enable_persistence(service: Service) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "ssm" / "parameters.json")
    visitor = ParameterStorePersistence(snapshot)
    service.accept_state_visitor(visitor)
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, visitor.save)
