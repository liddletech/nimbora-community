import pytest

from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url


@pytest.fixture
def start_ssm(tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory):
    def start(enabled=True):
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {"SERVICES": "ssm", "PERSISTENCE": "1" if enabled else "0"}
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        return running, aws_client_factory(endpoint_url=get_gateway_url(container)).ssm

    return start


@pytest.fixture
def saved_parameter(start_ssm):
    running, client = start_ssm()
    name = "/demo/key"
    client.put_parameter(
        Name=name, Type="SecureString", Value="first", Tags=[{"Key": "env", "Value": "local"}]
    )
    client.label_parameter_version(Name=name, Labels=["stable"])
    client.put_parameter(Name=name, Type="SecureString", Value="second", Overwrite=True)
    running.shutdown()
    return name


def test_parameter_store_recreation(saved_parameter, start_ssm):
    name = saved_parameter
    running, client = start_ssm(enabled=False)
    assert client.get_parameters(Names=[name])["InvalidParameters"] == [name]
    running.shutdown()

    running, client = start_ssm()
    current = client.get_parameter(Name=name, WithDecryption=True)["Parameter"]
    assert current["Value"] == "second"
    assert current["Version"] == 2
    previous = client.get_parameter(Name=f"{name}:stable", WithDecryption=True)["Parameter"]
    assert previous["Value"] == "first"
    tags = client.list_tags_for_resource(ResourceType="Parameter", ResourceId=name)
    assert tags["TagList"] == [{"Key": "env", "Value": "local"}]
    client.delete_parameters(Names=[name])
    running.shutdown()

    _, client = start_ssm()
    assert client.get_parameters(Names=[name])["InvalidParameters"] == [name]
