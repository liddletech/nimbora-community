"""AWS Config definitions and recorder status, scoped by account and region."""

from moto.config.models import ConfigBackend, ConfigRecorder, RecordingGroup, config_backends
from moto.core.exceptions import JsonRESTError

from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.state.snapshot_io import SnapshotCorrupt

MUTATIONS = {
    "PutConfigurationRecorder",
    "DeleteConfigurationRecorder",
    "StartConfigurationRecorder",
    "StopConfigurationRecorder",
    "PutDeliveryChannel",
    "DeleteDeliveryChannel",
    "PutConfigRule",
    "DeleteConfigRule",
    "TagResource",
    "UntagResource",
}

STATUS_FIELDS = {
    "lastStartTime": "last_start_time",
    "lastStopTime": "last_stop_time",
    "lastStatusChangeTime": "last_status_change_time",
    "lastStatus": "last_status",
    "lastErrorCode": "last_error_code",
    "lastErrorMessage": "last_error_message",
}


def dump_backend(backend: ConfigBackend) -> dict:
    if not (backend.recorders or backend.delivery_channels or backend.config_rules):
        return {}
    rules = []
    for rule in backend.config_rules.values():
        data = rule.to_dict()
        data.pop("AccountId", None)
        data.pop("InputParametersDict", None)
        # Moto represents tag scopes internally as a single-entry map.
        scope = data.get("Scope", {})
        if tags := scope.pop("Tags", None):
            scope["TagKey"], scope["TagValue"] = next(iter(tags.items()))
        rules.append(data)
    return {
        "recorders": [r.to_dict() for r in backend.recorders.values()],
        "channels": [c.to_dict() for c in backend.delivery_channels.values()],
        "rules": rules,
    }


def _restore(backend: ConfigBackend, data: dict) -> None:
    for entry in data["recorders"]:
        recorder = entry.copy()
        status = recorder.pop("status")
        backend.put_configuration_recorder(recorder)
        target = backend.recorders[recorder["name"]].status
        if status["name"] != target.name or type(status["recording"]) is not bool:
            raise ValueError
        target.recording = status["recording"]
        for key, attr in STATUS_FIELDS.items():
            if key in status:
                if type(status[key]) is not (int if key.endswith("Time") else str):
                    raise ValueError
                setattr(target, attr, status[key])
        if target.recording and not data["channels"]:
            raise ValueError

    # A channel can outlive its recorder. Moto requires a recorder only at creation.
    orphan = data["channels"] and not backend.recorders
    if orphan:
        backend.recorders["temporary"] = ConfigRecorder("", RecordingGroup())
    for channel in data["channels"]:
        backend.put_delivery_channel(channel)
    if orphan:
        backend.recorders.clear()

    ids = set()
    for entry in data["rules"]:
        definition = entry.copy()
        uid = definition.pop("ConfigRuleId")
        arn = definition.pop("ConfigRuleArn")
        updated = definition.pop("LastUpdatedTime")
        tags = definition.pop("Tags")
        if not uid.startswith("config-rule-") or uid in ids or type(updated) is not int:
            raise ValueError
        ids.add(uid)
        backend.put_config_rule(definition, [{"Key": k, "Value": v} for k, v in tags.items()])
        rule = backend.config_rules[definition["ConfigRuleName"]]
        if arn != rule.config_rule_arn.removesuffix(rule.config_rule_id) + uid:
            raise ValueError
        rule.config_rule_id = uid
        rule.config_rule_arn = arn
        rule.last_updated_time = updated
    if dump_backend(backend) != data:
        raise ValueError


def load_backend(backend: ConfigBackend, data: dict) -> None:
    """Validate in isolation before installing any restored resources."""
    restored = ConfigBackend(backend.region_name, backend.account_id)
    try:
        _restore(restored, data)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, JsonRESTError) as exc:
        raise SnapshotCorrupt("Invalid AWS Config snapshot") from exc
    backend.recorders = restored.recorders
    backend.delivery_channels = restored.delivery_channels
    backend.config_rules = restored.config_rules


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table,
        MUTATIONS,
        "config",
        config_backends,
        dump_backend,
        load_backend,
    )
