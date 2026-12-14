# SQS and SNS persistence

See the [beta persistence guide](persistence.md) for recovery, backups, and optional JSON encryption.

Build the fork and select the development image in Compose. Keep the same
`LOCALSTACK_VOLUME_DIR` to retain earlier service data.

```sh
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.15.0b1 -t localstack-messaging:dev .
export LOCALSTACK_IMAGE=localstack-messaging:dev PERSISTENCE=1
docker compose up -d
```

## Test delivery across a restart

Run these commands in the same terminal once LocalStack reports `Ready.`.
The timestamp gives the example a fresh queue and topic.

```sh
sqs() { docker compose exec -T localstack awslocal sqs "$@"; }
sns() { docker compose exec -T localstack awslocal sns "$@"; }
name="restart-$(date +%s)"
url=$(sqs create-queue --queue-name "$name" --query QueueUrl --output text)
arn=$(sqs get-queue-attributes --queue-url "$url" --attribute-names QueueArn --query Attributes.QueueArn --output text)
topic=$(sns create-topic --name "$name" --query TopicArn --output text)
sns subscribe --topic-arn "$topic" --protocol sqs --notification-endpoint "$arn" --attributes RawMessageDelivery=true
sns publish --topic-arn "$topic" --message before
sqs get-queue-attributes --queue-url "$url" --attribute-names ApproximateNumberOfMessages
```

SNS delivery is asynchronous. Repeat the last command until the count is
`1`, then recreate the container.

```sh
docker compose up -d --force-recreate localstack
```

Once ready, read the queued message, then publish another through the restored
subscription. The two responses should contain `before` and `after` in order.

```sh
url=$(sqs get-queue-url --queue-name "$name" --query QueueUrl --output text)
sqs receive-message --queue-url "$url" --wait-time-seconds 5 --query 'Messages[0].Body' --output text
sns publish --topic-arn "$topic" --message after
sqs receive-message --queue-url "$url" --wait-time-seconds 5 --query 'Messages[0].Body' --output text
```

A receive hides a message until its visibility timeout expires. Consumers must
delete processed messages using their receipt handles. To remove just these test
resources, run the following.

```sh
sns delete-topic --topic-arn "$topic"
sqs delete-queue --queue-url "$url"
```

## Scope and limitations

- `PERSISTENCE=1` enables both services. With persistence off, the services
  ignore saved state. Use one running instance per volume.
- `/var/lib/localstack/state/sqs/queues.json` stores standard and FIFO queues,
  settings, policies, tags, message bodies and attributes, receipt handles,
  receive counts, delay and visibility deadlines, FIFO groups and deduplication
  history. Time spent stopped counts toward deadlines. Message retention follows
  `SQS_ENABLE_MESSAGE_RETENTION_PERIOD`. Running message move tasks do not resume.
- `/var/lib/localstack/state/sns/topics.json` stores topics, attributes, policies,
  tags, subscriptions, confirmation tokens and filters. Restoring a subscription
  does not send a new notification. In-progress deliveries, SMS state, mobile
  platform applications and endpoints are outside this snapshot.
- Snapshots are independent. A successful SNS publish can precede SQS delivery.
  Wait for the message to arrive before stopping the container.
- Each service synchronously replaces its full JSON file on mutations.
  SQS receives also checkpoint state. Large backlogs increase latency and
  storage requirements. The snapshot strategy variables do not change this.
- The files are owner-only and **unencrypted by default**. Protect the volume and backups.
  A failed save may leave changes in memory. Stop the container before copying
  or restoring the state directory.
