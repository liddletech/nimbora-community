import json
from datetime import datetime

import pytest
from moto.route53.models import Route53Backend
from moto.ses.models import SESBackend


@pytest.fixture
def zone_backend(state_account_id, state_region_name):
    backend = Route53Backend(state_region_name, state_account_id)
    zone = backend.create_hosted_zone("example.test.", False, "reference", comment="test")
    zone.add_rrset({"Name": "api.example.test.", "Type": "A", "ResourceRecords": ["192.0.2.1"]})
    backend.resource_tags[zone.id]["stage"] = "test"
    return backend


@pytest.fixture
def email_backend(state_account_id, state_region_name):
    backend = SESBackend(state_region_name, state_account_id)
    backend.verify_domain("example.test")
    backend.verify_email_identity("sender@example.test")
    backend.create_configuration_set("orders")
    backend.add_template(
        {
            "template_name": "welcome",
            "subject_part": "Hello {{name}}",
            "text_part": "Welcome",
            "html_part": "<p>Welcome</p>",
            "Timestamp": datetime.now(),
        }
    )
    return backend


def test_zone_roundtrip(zone_backend, state_account_id, state_region_name):
    from localstack.services.route53.persistence import dump_backend, load_backend

    restored = Route53Backend(state_region_name, state_account_id)
    data = json.loads(json.dumps(dump_backend(zone_backend)))
    load_backend(restored, data)
    assert dump_backend(restored) == data
    zone = next(iter(restored.zones.values()))
    assert zone.rrsets[-1].records == ["192.0.2.1"]
    assert restored.resource_tags[zone.id]["stage"] == "test"
    restored.zones.clear()
    assert not dump_backend(restored)


def test_email_roundtrip(email_backend, state_account_id, state_region_name):
    from localstack.services.ses.persistence import dump_backend, load_backend

    restored = SESBackend(state_region_name, state_account_id)
    email_backend.sent_messages.append(object())
    data = json.loads(json.dumps(dump_backend(email_backend)))
    load_backend(restored, data)
    assert dump_backend(restored) == data
    assert restored.sent_messages == []
    assert set(restored.email_identities) == {"example.test", "sender@example.test"}
    assert restored.config_sets["orders"].configuration_set_name == "orders"
    assert restored.templates["welcome"]["subject_part"] == "Hello {{name}}"


def test_dns_skips_private_zones_and_routing_policies(zone_backend):
    from localstack.services.route53.persistence import dns_records

    zone = next(iter(zone_backend.zones.values()))
    [(name, record)] = dns_records(zone_backend)
    assert (name, record.target) == ("api.example.test.", "192.0.2.1")
    zone.private_zone = True
    assert not dns_records(zone_backend)
    zone.private_zone = False
    zone.rrsets[-1].set_identifier = "weighted"
    assert not dns_records(zone_backend)


def test_deleted_ses_resources_are_not_restored(email_backend):
    from localstack.services.ses.persistence import dump_backend

    email_backend.email_identities.clear()
    email_backend.templates.clear()
    email_backend.config_sets.clear()
    assert not dump_backend(email_backend)


@pytest.mark.parametrize("service", ["route53", "ses"])
def test_strict_backup_rejects_incomplete_backend(
    service, tmp_path, state_account_id, state_region_name
):
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt

    root = tmp_path / "state"
    snapshot = JsonSnapshot(root / service / "state.json")
    snapshot.save({state_account_id: {state_region_name: {"incomplete": True}}})
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_ses_restores_event_destination(email_backend, state_account_id, state_region_name):
    from localstack.services.ses.persistence import dump_backend, load_backend

    restored = SESBackend(state_region_name, state_account_id)
    email_backend.config_set_event_destination["orders"] = {"Name": "events", "Enabled": True}
    load_backend(restored, json.loads(json.dumps(dump_backend(email_backend))))
    assert restored.config_set_event_destination == email_backend.config_set_event_destination
    assert "events" in restored.event_destinations
