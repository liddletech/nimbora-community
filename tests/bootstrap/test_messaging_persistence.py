import pytest

from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url
from localstack.utils.sync import poll_condition


@pytest.fixture
def start_messaging(tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory):
    def start(enabled=True):
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {"SERVICES": "sqs,sns", "PERSISTENCE": "1" if enabled else "0"}
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        return running, aws_client_factory(endpoint_url=get_gateway_url(container))

    return start


def publish(sns, topic, body, kind):
    return sns.publish(
        TopicArn=topic,
        Message=body,
        MessageAttributes={"kind": {"DataType": "String", "StringValue": kind}},
    )


@pytest.fixture
def saved_subscription(start_messaging):
    running, client = start_messaging()
    url = client.sqs.create_queue(QueueName="events", tags={"env": "test"})["QueueUrl"]
    arn = client.sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    topic = client.sns.create_topic(Name="updates", Tags=[{"Key": "env", "Value": "test"}])[
        "TopicArn"
    ]
    subscription = client.sns.subscribe(
        TopicArn=topic,
        Protocol="sqs",
        Endpoint=arn,
        Attributes={"RawMessageDelivery": "true", "FilterPolicy": '{"kind":["keep"]}'},
    )
    publish(client.sns, topic, "before", "keep")

    def delivered():
        attributes = client.sqs.get_queue_attributes(
            QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"]
        )["Attributes"]
        return attributes["ApproximateNumberOfMessages"] == "1"

    assert poll_condition(delivered, timeout=10)
    running.shutdown()
    return topic, subscription["SubscriptionArn"]


def test_sns_to_sqs_recreation(saved_subscription, start_messaging):
    topic, subscription = saved_subscription
    running, client = start_messaging(enabled=False)
    assert not client.sqs.list_queues().get("QueueUrls")
    assert not client.sns.list_topics()["Topics"]
    running.shutdown()

    running, client = start_messaging()
    url = client.sqs.get_queue_url(QueueName="events")["QueueUrl"]
    assert client.sqs.list_queue_tags(QueueUrl=url)["Tags"] == {"env": "test"}
    assert client.sns.list_tags_for_resource(ResourceArn=topic)["Tags"] == [
        {"Key": "env", "Value": "test"}
    ]
    publish(client.sns, topic, "discard", "skip")
    publish(client.sns, topic, "after", "keep")
    for body in ("before", "after"):
        message = client.sqs.receive_message(QueueUrl=url, WaitTimeSeconds=5)["Messages"][0]
        assert message["Body"] == body
        client.sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
    client.sns.unsubscribe(SubscriptionArn=subscription)
    running.shutdown()

    _, client = start_messaging()
    assert not client.sns.list_subscriptions_by_topic(TopicArn=topic)["Subscriptions"]
    url = client.sqs.get_queue_url(QueueName="events")["QueueUrl"]
    assert not client.sqs.receive_message(QueueUrl=url).get("Messages")
