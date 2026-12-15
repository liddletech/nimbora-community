from unittest.mock import Mock

from localstack import constants
from localstack.runtime.main import print_runtime_information
from localstack.services.internal import InfoResource


def test_distribution_identity(capsys, monkeypatch):
    monkeypatch.setattr("localstack.services.internal.get_client_metadata", Mock())
    monkeypatch.setattr("localstack.services.internal.get_localstack_edition", lambda: "community")
    print_runtime_information()
    assert f"Nimbora-Community version: {constants.VERSION}" in capsys.readouterr().out
    info = InfoResource.get_info_data()
    assert info["distribution"] == "Nimbora-Community"
    assert info["upstream_version"] == "4.14.0"
    assert info["repository"] == "https://github.com/liddletech/nimbora-community"
    assert {"version", "edition", "is_docker", "uptime"} <= info.keys()
