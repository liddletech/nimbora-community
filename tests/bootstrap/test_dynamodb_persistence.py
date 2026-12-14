import pytest

from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url


@pytest.fixture(params=["default", "v2"])
def start_dynamodb(
    request, tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory
):
    def start():
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {
                        "SERVICES": "dynamodb,dynamodbstreams",
                        "PERSISTENCE": "1",
                        "PROVIDER_OVERRIDE_DYNAMODB": request.param,
                    }
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        return running, aws_client_factory(endpoint_url=get_gateway_url(container)).dynamodb

    return start


@pytest.fixture
def create_persistent_table():
    def create(client):
        return client.create_table(
            TableName="PersistenceTest",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )

    return create


@pytest.fixture
def saved_table(start_dynamodb, create_persistent_table):
    running, client = start_dynamodb()
    table = create_persistent_table(client)["TableDescription"]
    name = table["TableName"]
    client.put_item(TableName=name, Item={"pk": {"S": "sample"}})
    client.update_time_to_live(
        TableName=name, TimeToLiveSpecification={"AttributeName": "expires", "Enabled": True}
    )
    client.tag_resource(ResourceArn=table["TableArn"], Tags=[{"Key": "env", "Value": "dev"}])
    running.shutdown()
    return table


def test_dynamodb_recreation(saved_table, start_dynamodb, create_persistent_table):
    name = saved_table["TableName"]
    key = {"pk": {"S": "sample"}}
    running, client = start_dynamodb()
    table = client.describe_table(TableName=name)["Table"]
    assert table["TableId"] == saved_table["TableId"]
    assert client.get_item(TableName=name, Key=key)["Item"] == key
    assert client.list_tags_of_resource(ResourceArn=table["TableArn"])["Tags"] == [
        {"Key": "env", "Value": "dev"}
    ]
    assert client.describe_time_to_live(TableName=name)["TimeToLiveDescription"] == {
        "AttributeName": "expires",
        "TimeToLiveStatus": "ENABLED",
    }
    client.delete_table(TableName=name)
    running.shutdown()

    _, client = start_dynamodb()
    replacement = create_persistent_table(client)["TableDescription"]
    assert replacement["TableId"] != table["TableId"]
    assert "Item" not in client.get_item(TableName=name, Key=key)
    assert not client.list_tags_of_resource(ResourceArn=replacement["TableArn"])["Tags"]
    ttl = client.describe_time_to_live(TableName=name)["TimeToLiveDescription"]
    assert ttl["TimeToLiveStatus"] == "DISABLED"
