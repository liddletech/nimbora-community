"""Private ECR control-plane operations supported by the local Moto backend."""

import json
import re

from localstack.aws.api import CommonServiceException, RequestContext
from localstack.services.moto import call_moto

MUTATIONS = {
    "CreateRepository",
    "DeleteRepository",
    "PutImage",
    "BatchDeleteImage",
    "PutImageScanningConfiguration",
    "PutImageTagMutability",
    "SetRepositoryPolicy",
    "DeleteRepositoryPolicy",
    "PutLifecyclePolicy",
    "DeleteLifecyclePolicy",
    "TagResource",
    "UntagResource",
}
OPERATIONS = MUTATIONS | {
    "DescribeRepositories",
    "ListImages",
    "DescribeImages",
    "BatchGetImage",
    "GetRepositoryPolicy",
    "GetLifecyclePolicy",
    "ListTagsForResource",
}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def dispatch(context: RequestContext, request: dict) -> dict:
    if request.get("registryId", context.account_id) != context.account_id:
        raise CommonServiceException(
            "InvalidParameterException", "Cross-account registries are unsupported"
        )
    if context.operation.name == "PutImage":
        try:
            manifest = json.loads(request["imageManifest"])
            if not isinstance(manifest, dict) or not isinstance(
                request.get("imageManifestMediaType") or manifest.get("mediaType"), str
            ):
                raise ValueError
            if "imageDigest" in request and not DIGEST.fullmatch(request["imageDigest"]):
                raise ValueError
        except (ValueError, KeyError, TypeError) as exc:
            raise CommonServiceException(
                "InvalidParameterException", "Invalid image manifest, media type or digest"
            ) from exc
    return call_moto(context)
