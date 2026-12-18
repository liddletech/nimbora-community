import json
from urllib.request import urlopen

import pytest

from localstack.constants import AWS_REGION_US_EAST_1
from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url


@pytest.fixture
def start_stack(tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory):
    def start():
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {
                        "PERSISTENCE": "1",
                        "SERVICES": "ssm,s3,dynamodb,dynamodbstreams,secretsmanager,sqs,sns,iam",
                    }
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        endpoint = get_gateway_url(container, hostname="127.0.0.1")
        return running, aws_client_factory(endpoint_url=endpoint)

    return start


@pytest.fixture
def damaged_stack(start_stack):
    running, client = start_stack()
    client.iam.create_user(UserName="recovery-user")
    client.iam.create_access_key(UserName="recovery-user")
    client.ssm.put_parameter(Name="/demo/key", Value="example", Type="String")
    client.secretsmanager.create_secret(Name="demo/example", SecretString="secret")
    client.sns.create_topic(Name="updates")
    queue = client.sqs.create_queue(QueueName="events")
    client.sqs.send_message(QueueUrl=queue["QueueUrl"], MessageBody="message")
    options = {}
    if client.s3.meta.region_name != AWS_REGION_US_EAST_1:
        options["CreateBucketConfiguration"] = {"LocationConstraint": client.s3.meta.region_name}
    client.s3.create_bucket(Bucket="recovery-example", **options)
    client.s3.put_object(Bucket="recovery-example", Key="sample", Body=b"object")
    client.dynamodb.create_table(
        TableName="Example",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    client.dynamodb.put_item(TableName="Example", Item={"pk": {"S": "item"}})
    running.exec_in_container(
        command=[
            "python",
            "-c",
            """
from pathlib import Path
for mirror in Path('/var/lib/localstack/state').rglob('*.json.mirror'):
    primary = mirror.with_suffix('')
    if 's3' in primary.parts:
        primary.unlink()
    else:
        primary.write_bytes(b'{')
""",
        ]
    )
    running.shutdown()
    return start_stack()


def test_recover_all_services(damaged_stack):
    running, client = damaged_stack
    assert client.iam.get_user(UserName="recovery-user")["User"]["UserName"] == "recovery-user"
    assert not client.iam.list_access_keys(UserName="recovery-user")["AccessKeyMetadata"]
    assert client.ssm.get_parameter(Name="/demo/key")["Parameter"]["Value"] == "example"
    assert (
        client.secretsmanager.get_secret_value(SecretId="demo/example")["SecretString"] == "secret"
    )
    assert client.sns.list_topics()["Topics"][0]["TopicArn"].endswith(":updates")
    url = client.sqs.get_queue_url(QueueName="events")["QueueUrl"]
    assert client.sqs.receive_message(QueueUrl=url)["Messages"][0]["Body"] == "message"
    assert client.s3.get_object(Bucket="recovery-example", Key="sample")["Body"].read() == b"object"
    key = {"pk": {"S": "item"}}
    assert client.dynamodb.get_item(TableName="Example", Key=key)["Item"] == key
    with urlopen(f"{client.iam.meta.endpoint_url}/_localstack/persistence", timeout=5) as response:
        assert json.load(response)["snapshots"]["recoveries"] == 7
