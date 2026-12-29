from localstack.aws.forwarder import HttpFallbackDispatcher
from localstack.services.plugins import (
    Service,
    aws_provider,
)


@aws_provider()
def acm():
    from localstack import config
    from localstack.services.acm.provider import AcmProvider
    from localstack.services.moto import MotoFallbackDispatcher

    service = Service.for_provider(AcmProvider(), dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.acm.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def apigateway():
    return _apigateway_service()


def _apigateway_service() -> Service:
    from localstack import config
    from localstack.services.apigateway.next_gen.provider import ApigatewayNextGenProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = ApigatewayNextGenProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.apigateway.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider(api="apigateway", name="next_gen")
def apigateway_next_gen():
    return _apigateway_service()


@aws_provider(api="apigateway", name="legacy")
def apigateway_legacy():
    from localstack.services.apigateway.legacy.provider import ApigatewayProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = ApigatewayProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


def _appconfig_service(name: str) -> Service:
    from localstack import config
    from localstack.aws.skeleton import Skeleton
    from localstack.aws.spec import load_service
    from localstack.services.appconfig.provider import DATA_OPERATIONS, OPERATIONS, dispatch

    operations = OPERATIONS if name == "appconfig" else DATA_OPERATIONS
    service = Service(
        name, skeleton=Skeleton(load_service(name), dict.fromkeys(operations, dispatch))
    )
    if name == "appconfig" and config.PERSISTENCE:
        from localstack.services.appconfig.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def appconfig():
    return _appconfig_service("appconfig")


@aws_provider()
def appconfigdata():
    return _appconfig_service("appconfigdata")


@aws_provider(api="cloudformation", name="engine-legacy")
def cloudformation():
    from localstack.services.cloudformation.provider import CloudformationProvider

    provider = CloudformationProvider()
    return Service.for_provider(provider)


@aws_provider(api="cloudformation")
def cloudformation_v2():
    from localstack.services.cloudformation.v2.provider import CloudformationProviderV2

    provider = CloudformationProviderV2()
    return Service.for_provider(provider)


@aws_provider(api="config")
def awsconfig():
    from localstack import config
    from localstack.services.configservice.provider import ConfigProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = ConfigProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.configservice.persistence import enable_persistence

        enable_persistence(service)
    return service


def _cloudwatch_service() -> Service:
    from localstack import config
    from localstack.services.cloudwatch.provider_v2 import CloudwatchProvider

    provider = CloudwatchProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.cloudwatch.persistence import enable_persistence

        enable_persistence(service, provider.alarm_scheduler)
    return service


@aws_provider(api="cloudwatch", name="default")
def cloudwatch():
    return _cloudwatch_service()


@aws_provider(api="cloudwatch", name="v1")
def cloudwatch_v1():
    from localstack.services.cloudwatch.provider import CloudwatchProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = CloudwatchProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider(api="cloudwatch", name="v2")
def cloudwatch_v2():
    return _cloudwatch_service()


def _dynamodb_service(provider) -> Service:
    from localstack import config

    service = Service.for_provider(
        provider,
        dispatch_table_factory=lambda _provider: HttpFallbackDispatcher(
            _provider, _provider.get_forward_url
        ),
    )
    if config.PERSISTENCE and provider.server.db_path and config.SNAPSHOT_SAVE_STRATEGY != "MANUAL":
        from localstack.services.dynamodb.persistence import enable_persistence
        from localstack.services.dynamodbstreams import persistence

        persistence.enable_persistence()

        enable_persistence(service)
    return service


@aws_provider()
def dynamodb():
    from localstack.services.dynamodb.provider import DynamoDBProvider

    return _dynamodb_service(DynamoDBProvider())


@aws_provider(api="dynamodbstreams", name="v2")
def dynamodbstreams_v2():
    from localstack.services.dynamodbstreams.v2.provider import DynamoDBStreamsProvider

    provider = DynamoDBStreamsProvider()
    return Service.for_provider(provider)


@aws_provider(api="dynamodb", name="v2")
def dynamodb_v2():
    from localstack.services.dynamodb.v2.provider import DynamoDBProvider

    return _dynamodb_service(DynamoDBProvider())


@aws_provider()
def dynamodbstreams():
    from localstack import config
    from localstack.services.dynamodbstreams import persistence
    from localstack.services.dynamodbstreams.provider import DynamoDBStreamsProvider

    if config.PERSISTENCE:
        persistence.enable_persistence()
    provider = DynamoDBStreamsProvider()
    return Service.for_provider(provider)


@aws_provider()
def ecr():
    from localstack import config
    from localstack.aws.skeleton import Skeleton
    from localstack.aws.spec import load_service
    from localstack.services.ecr.provider import OPERATIONS, dispatch

    service = Service(
        "ecr", skeleton=Skeleton(load_service("ecr"), dict.fromkeys(OPERATIONS, dispatch))
    )
    if config.PERSISTENCE:
        from localstack.services.ecr.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def ec2():
    from localstack import config
    from localstack.services.ec2.provider import Ec2Provider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = Ec2Provider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.ec2.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def es():
    from localstack.services.es.provider import EsProvider

    provider = EsProvider()
    return Service.for_provider(provider)


@aws_provider()
def firehose():
    from localstack import config
    from localstack.services.firehose.provider import FirehoseProvider

    service = Service.for_provider(FirehoseProvider())
    if config.PERSISTENCE:
        from localstack.services.firehose.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def iam():
    from localstack import config
    from localstack.services.iam.provider import IamProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = IamProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.iam.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def sts():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.sts.provider import StsProvider

    provider = StsProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def kinesis():
    from localstack import config
    from localstack.services.kinesis.provider import KinesisProvider

    provider = KinesisProvider()
    service = Service.for_provider(
        provider,
        dispatch_table_factory=lambda _provider: HttpFallbackDispatcher(
            _provider, _provider.get_forward_url
        ),
    )
    if config.PERSISTENCE and config.KINESIS_PERSISTENCE:
        from localstack.services.kinesis.persistence import enable_persistence

        enable_persistence(service, provider.server_manager)
    return service


@aws_provider()
def kms():
    from localstack import config
    from localstack.services.kms.provider import KmsProvider

    service = Service.for_provider(KmsProvider())
    if config.PERSISTENCE:
        from localstack.services.kms.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider(api="lambda")
def lambda_():
    return _lambda_service()


def _lambda_service():
    from localstack import config
    from localstack.services.lambda_.provider import LambdaProvider

    provider = LambdaProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.lambda_.persistence import enable_persistence

        enable_persistence(service, provider)
    return service


@aws_provider(api="lambda", name="asf")
def lambda_asf():
    return _lambda_service()


@aws_provider(api="lambda", name="v2")
def lambda_v2():
    return _lambda_service()


@aws_provider()
def logs():
    from localstack import config
    from localstack.services.logs.provider import LogsProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = LogsProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.logs.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def opensearch():
    from localstack.services.opensearch.provider import OpensearchProvider

    provider = OpensearchProvider()
    return Service.for_provider(provider)


@aws_provider()
def redshift():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.redshift.provider import RedshiftProvider

    provider = RedshiftProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def route53():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.route53.provider import Route53Provider

    provider = Route53Provider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.route53.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def route53resolver():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.route53resolver.provider import Route53ResolverProvider

    service = Service.for_provider(
        Route53ResolverProvider(), dispatch_table_factory=MotoFallbackDispatcher
    )
    if config.PERSISTENCE:
        from localstack.services.route53resolver.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def s3():
    from localstack import config
    from localstack.services.s3.provider import S3Provider

    provider = S3Provider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.s3.persistence import enable_persistence

        enable_persistence(service, provider)
    return service


@aws_provider()
def s3control():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.s3control.provider import S3ControlProvider

    provider = S3ControlProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def scheduler():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.scheduler.provider import SchedulerProvider

    provider = SchedulerProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.scheduler.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def secretsmanager():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.secretsmanager.provider import SecretsmanagerProvider

    provider = SecretsmanagerProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.secretsmanager.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider(api="service-quotas")
def servicequotas():
    from localstack import config
    from localstack.services.servicequotas.provider import QuotaService

    service = QuotaService()
    if config.PERSISTENCE:
        from localstack.services.servicequotas.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def servicediscovery():
    from localstack import config
    from localstack.aws.skeleton import Skeleton
    from localstack.aws.spec import load_service
    from localstack.services.servicediscovery.provider import OPERATIONS, dispatch

    service = Service(
        "servicediscovery",
        skeleton=Skeleton(load_service("servicediscovery"), dict.fromkeys(OPERATIONS, dispatch)),
    )
    if config.PERSISTENCE:
        from localstack.services.servicediscovery.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def ses():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.ses.provider import SesProvider

    provider = SesProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.ses.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def sns():
    from localstack import config
    from localstack.services.sns.provider import SnsProvider

    provider = SnsProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.sns.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider()
def sqs():
    from localstack import config
    from localstack.services.sqs.provider import SqsProvider

    provider = SqsProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.sqs.persistence import enable_persistence

        enable_persistence(service, provider)
    return service


@aws_provider()
def ssm():
    from localstack import config
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.ssm.provider import SsmProvider

    provider = SsmProvider()
    service = Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
    if config.PERSISTENCE:
        from localstack.services.ssm.persistence import enable_persistence

        enable_persistence(service)
    return service


@aws_provider(api="events", name="default")
def events():
    return _events_service()


def _events_service() -> Service:
    from localstack import config
    from localstack.services.events.provider import EventsProvider

    provider = EventsProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.events.persistence import enable_persistence

        enable_persistence(service, provider)
    return service


@aws_provider(api="events", name="v2")
def events_v2():
    return _events_service()


@aws_provider(api="events", name="v1")
def events_v1():
    from localstack.services.events.v1.provider import EventsProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = EventsProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider(api="events", name="legacy")
def events_legacy():
    from localstack.services.events.v1.provider import EventsProvider
    from localstack.services.moto import MotoFallbackDispatcher

    provider = EventsProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def stepfunctions():
    return _stepfunctions_service()


def _stepfunctions_service() -> Service:
    from localstack import config
    from localstack.services.stepfunctions.provider import StepFunctionsProvider

    provider = StepFunctionsProvider()
    service = Service.for_provider(provider)
    if config.PERSISTENCE:
        from localstack.services.stepfunctions.persistence import enable_persistence

        enable_persistence(service, provider)
    return service


# TODO: remove with 4.1.0 to allow smooth deprecation path for users that have v2 set manually
@aws_provider(api="stepfunctions", name="v2")
def stepfunctions_v2():
    return _stepfunctions_service()


@aws_provider()
def swf():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.swf.provider import SWFProvider

    provider = SWFProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def resourcegroupstaggingapi():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.resourcegroupstaggingapi.provider import (
        ResourcegroupstaggingapiProvider,
    )

    provider = ResourcegroupstaggingapiProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider(api="resource-groups")
def resource_groups():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.resource_groups.provider import ResourceGroupsProvider

    provider = ResourceGroupsProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def support():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.support.provider import SupportProvider

    provider = SupportProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)


@aws_provider()
def transcribe():
    from localstack.services.moto import MotoFallbackDispatcher
    from localstack.services.transcribe.provider import TranscribeProvider

    provider = TranscribeProvider()
    return Service.for_provider(provider, dispatch_table_factory=MotoFallbackDispatcher)
