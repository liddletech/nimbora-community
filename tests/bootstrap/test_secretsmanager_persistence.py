import pytest

from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url


@pytest.fixture
def start_secretsmanager(
    tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory
):
    def start(enabled=True):
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {"SERVICES": "secretsmanager", "PERSISTENCE": "1" if enabled else "0"}
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        return running, aws_client_factory(endpoint_url=get_gateway_url(container)).secretsmanager

    return start


@pytest.fixture
def saved_secrets(start_secretsmanager):
    running, client = start_secretsmanager()
    initial = client.create_secret(Name="demo/example", SecretString="initial")
    secret_id = initial["ARN"]
    current = client.put_secret_value(SecretId=secret_id, SecretString='{"test":true}')
    pending = client.put_secret_value(
        SecretId=secret_id, SecretBinary=b"\x00\xff", VersionStages=["AWSPENDING"]
    )
    client.tag_resource(SecretId=secret_id, Tags=[{"Key": "env", "Value": "test"}])
    binary = client.create_secret(Name="demo/binary", SecretBinary=b"\xff\x00")
    client.delete_secret(SecretId=binary["ARN"], RecoveryWindowInDays=7)
    running.shutdown()
    return initial, current, pending, binary


def test_secretsmanager_recreation(saved_secrets, start_secretsmanager):
    initial, current, pending, binary = saved_secrets
    running, client = start_secretsmanager(enabled=False)
    assert client.list_secrets()["SecretList"] == []
    running.shutdown()

    running, client = start_secretsmanager()
    secret_id = initial["ARN"]
    info = client.describe_secret(SecretId=secret_id)
    assert info["Tags"] == [{"Key": "env", "Value": "test"}]
    assert info["VersionIdsToStages"] == {
        initial["VersionId"]: ["AWSPREVIOUS"],
        current["VersionId"]: ["AWSCURRENT"],
        pending["VersionId"]: ["AWSPENDING"],
    }
    assert client.get_secret_value(SecretId=secret_id)["SecretString"] == '{"test":true}'
    assert (
        client.get_secret_value(SecretId=secret_id, VersionStage="AWSPENDING")["SecretBinary"]
        == b"\x00\xff"
    )
    assert client.describe_secret(SecretId=binary["ARN"])["DeletedDate"]
    client.restore_secret(SecretId=binary["ARN"])
    client.delete_secret(SecretId=secret_id, ForceDeleteWithoutRecovery=True)
    running.shutdown()

    _, client = start_secretsmanager()
    assert client.get_secret_value(SecretId=binary["ARN"])["SecretBinary"] == b"\xff\x00"
    with pytest.raises(client.exceptions.ResourceNotFoundException):
        client.describe_secret(SecretId=secret_id)
