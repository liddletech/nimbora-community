"""Regional Service Quotas reads and local override management."""

import math
from threading import RLock

from moto.servicequotas.resources.default_quotas.vpc import VPC_DEFAULT_QUOTAS

from localstack.aws.api import CommonServiceException, RequestContext
from localstack.aws.skeleton import Skeleton
from localstack.aws.spec import load_service
from localstack.services.plugins import Service
from localstack.services.stores import AccountRegionBundle, BaseStore, LocalAttribute
from localstack.utils.aws.arns import get_partition

SERVICE = "service-quotas"
OPERATIONS = {
    "ListServices",
    "ListAWSDefaultServiceQuotas",
    "GetAWSDefaultServiceQuota",
    "ListServiceQuotas",
    "GetServiceQuota",
}
CATALOG = {
    "ec2": {
        "L-1216C47A": {
            "ServiceCode": "ec2",
            "ServiceName": "Amazon Elastic Compute Cloud (Amazon EC2)",
            "QuotaCode": "L-1216C47A",
            "QuotaName": "Running On-Demand Standard (A, C, D, H, I, M, R, T, Z) instances",
            "Adjustable": True,
            "GlobalQuota": False,
            "Unit": "None",
            "Value": 5.0,
        }
    },
    "lambda": {
        "L-B99A9384": {
            "ServiceCode": "lambda",
            "ServiceName": "AWS Lambda",
            "QuotaCode": "L-B99A9384",
            "QuotaName": "Concurrent executions",
            "Adjustable": True,
            "GlobalQuota": False,
            "Unit": "None",
            "Value": 1000.0,
        }
    },
    "vpc": {item["QuotaCode"]: item for item in VPC_DEFAULT_QUOTAS},
}


class QuotaStore(BaseStore):
    overrides: dict = LocalAttribute(default=dict)


def valid_value(value: object) -> bool:
    if type(value) not in (float, int):
        return False
    try:
        return value >= 0 and math.isfinite(value)
    except OverflowError:
        return False


def lookup(service: str, code: str) -> dict:
    if code not in CATALOG.get(service, {}):
        raise CommonServiceException("NoSuchResourceException", "Unknown service or quota code")
    return CATALOG[service][code]


def page(items: list, key: str, request: dict) -> dict:
    limit = request.get("MaxResults", 100)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise CommonServiceException(
            "IllegalArgumentException", "MaxResults must be between 1 and 100"
        )
    token = request.get("NextToken")
    start = 0
    if token is not None:
        if (
            not token.isascii()
            or not token.isdecimal()
            or len(token) > 10
            or not 0 < int(token) < len(items)
        ):
            raise CommonServiceException("InvalidPaginationTokenException", "Invalid NextToken")
        start = int(token)
    end = start + limit
    result = {key: items[start:end]}
    if end < len(items):
        result["NextToken"] = str(end)
    return result


class QuotaService(Service):
    def __init__(self):
        self.stores = AccountRegionBundle(SERVICE, QuotaStore)
        self._quota_lock = RLock()
        self.persistence = None
        super().__init__(
            SERVICE,
            skeleton=Skeleton(load_service(SERVICE), dict.fromkeys(OPERATIONS, self.dispatch)),
        )

    def quota(
        self, account: str, region: str, service: str, code: str, default: bool = False
    ) -> dict:
        result = lookup(service, code).copy()
        owner = "" if default else account
        result["QuotaArn"] = (
            f"arn:{get_partition(region)}:servicequotas:{region}:{owner}:{service}/{code}"
        )
        if not default:
            with self._quota_lock:
                overrides = self.stores[account][region].overrides
                result["Value"] = overrides.get(service, {}).get(code, result["Value"])
            result["QuotaAppliedAtLevel"] = "ACCOUNT"
        return result

    def dispatch(self, context: RequestContext, request: dict) -> dict:
        with self._quota_lock:
            return self._read(context, request)

    def _read(self, context: RequestContext, request: dict) -> dict:
        operation = context.operation.name
        if operation == "ListServices":
            services = [
                {"ServiceCode": code, "ServiceName": next(iter(items.values()))["ServiceName"]}
                for code, items in CATALOG.items()
            ]
            return page(services, "Services", request)
        service = request["ServiceCode"]
        if service not in CATALOG:
            raise CommonServiceException("NoSuchResourceException", "Unknown service code")
        if "ContextId" in request or request.get("QuotaAppliedAtLevel", "ACCOUNT") not in (
            "ACCOUNT",
            "ALL",
            "RESOURCE",
        ):
            raise CommonServiceException(
                "IllegalArgumentException", "Only account-level quotas are supported"
            )
        default = operation in {"GetAWSDefaultServiceQuota", "ListAWSDefaultServiceQuotas"}

        def resolve(code):
            return self.quota(context.account_id, context.region, service, code, default)

        if operation in ("GetAWSDefaultServiceQuota", "GetServiceQuota"):
            return {"Quota": resolve(request["QuotaCode"])}
        codes = [request["QuotaCode"]] if "QuotaCode" in request else sorted(CATALOG[service])
        items = (
            []
            if request.get("QuotaAppliedAtLevel") == "RESOURCE"
            else [resolve(code) for code in codes]
        )
        return page(items, "Quotas", request)

    def set_override(
        self, account: str, region: str, service: str, code: str, value: float
    ) -> dict:
        if not lookup(service, code)["Adjustable"] or not valid_value(value):
            raise CommonServiceException(
                "IllegalArgumentException", "Use an adjustable quota and a finite nonnegative value"
            )
        with self._quota_lock:
            self.stores[account][region].overrides.setdefault(service, {})[code] = float(value)
            if self.persistence:
                self.persistence.save()
            return self.quota(account, region, service, code)

    def clear_override(self, account: str, region: str, service: str, code: str) -> dict:
        lookup(service, code)
        with self._quota_lock:
            overrides = self.stores[account][region].overrides
            if service in overrides:
                overrides[service].pop(code, None)
                if not overrides[service]:
                    del overrides[service]
                if self.persistence:
                    self.persistence.save()
            return self.quota(account, region, service, code)
