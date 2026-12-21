"""SES v1 configuration snapshots. Exclude sent messages and receipt rules."""

from datetime import datetime

from moto.ses import ses_backends
from moto.ses.models import ConfigurationSet, SESBackend

from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.utils.time import timestamp_millis

MUTATIONS = {
    "VerifyEmailIdentity",
    "VerifyEmailAddress",
    "VerifyDomainIdentity",
    "VerifyDomainDkim",
    "DeleteIdentity",
    "DeleteVerifiedEmailAddress",
    "SetIdentityNotificationTopic",
    "SetIdentityFeedbackForwardingEnabled",
    "SetIdentityMailFromDomain",
    "SetIdentityHeadersInNotificationsEnabled",
    "CreateTemplate",
    "UpdateTemplate",
    "DeleteTemplate",
    "CreateConfigurationSet",
    "DeleteConfigurationSet",
    "CreateConfigurationSetEventDestination",
    "DeleteConfigurationSetEventDestination",
    "UpdateConfigurationSetReputationMetricsEnabled",
}
IDENTITY_SETTINGS = (
    "sns_topics",
    "identity_mail_from_domains",
    "dkim_tokens",
    "identity_headers_in_notifications_enabled",
)


def dump_backend(backend: SESBackend) -> dict:
    if not (backend.email_identities or backend.templates or backend.config_sets):
        return {}
    templates = {}
    for name, template in backend.templates.items():
        fields = template.copy()
        if isinstance(fields.get("Timestamp"), datetime):
            fields["Timestamp"] = timestamp_millis(fields["Timestamp"])
        templates[name] = fields
    return {
        "identities": {
            name: identity.feedback_forwarding_status
            for name, identity in backend.email_identities.items()
        },
        "settings": {
            field: {
                name: value
                for name, value in getattr(backend, field, {}).items()
                if name in backend.email_identities
            }
            for field in IDENTITY_SETTINGS
        },
        "templates": templates,
        "config_sets": {
            name: {
                "reputation_options": item.reputation_options,
                "sending_options": item.enabled,
                "tracking_options": item.tracking_options,
                "delivery_options": item.delivery_options,
            }
            for name, item in backend.config_sets.items()
        },
        "destinations": {
            name: dest
            for name, dest in backend.config_set_event_destination.items()
            if name in backend.config_sets
        },
    }


def load_backend(backend: SESBackend, data: dict) -> None:
    for name, enabled in data["identities"].items():
        identity = backend.create_email_identity_v2(name, None, None, None)
        identity.feedback_forwarding_status = enabled
    for field in IDENTITY_SETTINGS:
        setattr(backend, field, data["settings"][field])
    backend.templates.update(data["templates"])
    for name, options in data["config_sets"].items():
        backend.config_sets[name] = ConfigurationSet(name, **options)
    for name, dest in data["destinations"].items():
        backend.create_configuration_set_event_destination(name, dest)


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table, MUTATIONS, "ses", ses_backends, dump_backend, load_backend
    )
