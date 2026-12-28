"""Restore Moto ACM certificates from encrypted service snapshots."""

from datetime import datetime
from uuid import UUID

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from moto.acm.models import AWSCertificateManagerBackend, CertBundle, TagHolder, acm_backends

from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import get_partition

MUTATIONS = {
    "RequestCertificate",
    "ImportCertificate",
    "DeleteCertificate",
    "AddTagsToCertificate",
    "RemoveTagsFromCertificate",
}


def dump_backend(backend: AWSCertificateManagerBackend) -> dict:
    if not backend._certificates:
        return {}
    certificates = {}
    for arn, bundle in backend._certificates.items():
        certificates[arn] = {
            "cert": bundle.cert.decode(),
            "key": bundle.key.decode(),
            "chain": bundle.chain.decode(),
            "created_at": bundle.created_at.isoformat(),
            "type": bundle.type,
            "status": bundle.status,
            "authority": bundle.cert_authority_arn,
            "options": bundle.cert_options,
            "validation": getattr(bundle, "domain_validation_options", None),
            "in_use_by": bundle.in_use_by,
            "tags": dict(bundle.tags),
        }
    tokens = {
        token: {"arn": item["arn"], "expires": item["expires"].isoformat()}
        for token, item in backend._idempotency_tokens.items()
        if item["arn"] in certificates
    }
    return {"certificates": certificates, "tokens": tokens}


def _restore_bundle(arn: str, record: dict) -> CertBundle:
    # Import rejects expired certificates and appends a root to the supplied chain.
    # Rehydrate the original bytes and let Moto handle expiry on the next read.
    bundle = CertBundle.__new__(CertBundle)
    bundle.arn = arn
    bundle.cert = record["cert"].encode()
    bundle.key = record["key"].encode()
    bundle.chain = record["chain"].encode()
    bundle._cert = x509.load_pem_x509_certificate(bundle.cert)
    bundle._key = load_pem_private_key(bundle.key, password=None)
    x509.load_pem_x509_certificates(bundle.chain)
    bundle.common_name = bundle._cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[
        0
    ].value
    bundle.created_at = datetime.fromisoformat(record["created_at"])
    bundle.type = record["type"]
    bundle.status = record["status"]
    bundle.cert_authority_arn = record["authority"]
    bundle.cert_options = record["options"]
    bundle.domain_validation_options = record["validation"]
    bundle.in_use_by = record["in_use_by"]
    bundle.tags = TagHolder(record["tags"])
    if (
        bundle.created_at.tzinfo is not None
        or bundle.type not in ("AMAZON_ISSUED", "IMPORTED", "PRIVATE")
        or bundle.status not in ("PENDING_VALIDATION", "ISSUED", "EXPIRED")
        or not isinstance(bundle.cert_options, dict)
        or not isinstance(bundle.in_use_by, list)
        or not all(isinstance(tag, str) or tag is None for tag in bundle.tags.values())
    ):
        raise ValueError
    return bundle


def load_backend(backend: AWSCertificateManagerBackend, data: dict) -> None:
    prefix = f"arn:{get_partition(backend.region_name)}:acm:{backend.region_name}:{backend.account_id}:certificate/"
    certificates = {}
    tokens = {}
    try:
        for arn, record in data["certificates"].items():
            if not arn.startswith(prefix) or str(UUID(arn[len(prefix) :])) != arn[len(prefix) :]:
                raise ValueError
            certificates[arn] = _restore_bundle(arn, record)
        for token, item in data["tokens"].items():
            expires = datetime.fromisoformat(item["expires"])
            if item["arn"] not in certificates or expires.tzinfo is not None:
                raise ValueError
            tokens[token] = {"arn": item["arn"], "expires": expires}
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, UnsupportedAlgorithm):
        raise SnapshotCorrupt("Invalid ACM certificate snapshot") from None
    backend._certificates.update(certificates)
    backend._idempotency_tokens.update(tokens)


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table, MUTATIONS, "acm", acm_backends, dump_backend, load_backend
    )
