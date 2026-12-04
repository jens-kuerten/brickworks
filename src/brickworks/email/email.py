import logging

from brickworks.email.env import settings
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.schemas import EmailAttachment
from brickworks.email.services.email_connector_service import EmailConnectorService, connector_sender
from brickworks.email.transports import EmailSender, EmailTransportBase, OutgoingEmail, get_email_transport

logger = logging.getLogger(__name__)


def is_recipient_allowed(recipient_email: str) -> bool:
    """False if EMAIL_RECIPIENT_ALLOWLIST is set and doesn't cover the recipient (see env.py)."""
    entries = [e.strip().lower() for e in settings.EMAIL_RECIPIENT_ALLOWLIST.split(",") if e.strip()]
    if not entries:
        return True
    email = recipient_email.strip().lower()
    domain = email.rpartition("@")[2]
    return any(email == e or (e.startswith("@") and domain == e[1:]) for e in entries)


def get_default_route() -> tuple[EmailTransportBase, dict, EmailSender]:
    """The env-configured platform transport, used by every tenant without an active EmailConnectorModel."""
    if all(
        [
            settings.MAILJET_API_KEY,
            settings.MAILJET_API_SECRET,
            settings.MAILJET_FROM_EMAIL,
            settings.MAILJET_FROM_NAME,
            settings.MAILJET_REPLY_TO_EMAIL,
        ]
    ):
        # prioritize mailjet if both are configured, as it's more robust and provides better error handling
        return (
            get_email_transport("mailjet"),
            {"api_key": settings.MAILJET_API_KEY, "api_secret": settings.MAILJET_API_SECRET},
            EmailSender(
                email=settings.MAILJET_FROM_EMAIL,
                name=settings.MAILJET_FROM_NAME,
                reply_to=settings.MAILJET_REPLY_TO_EMAIL,
            ),
        )
    if all(
        [
            settings.EMAIL_SMTP_SERVER,
            settings.EMAIL_SMTP_PORT,
            settings.EMAIL_SMTP_USER,
            settings.EMAIL_SMTP_PASSWORD,
            settings.EMAIL_SMTP_FROM,
        ]
    ):
        return (
            get_email_transport("smtp"),
            {
                "host": settings.EMAIL_SMTP_SERVER,
                "port": str(settings.EMAIL_SMTP_PORT),
                "username": settings.EMAIL_SMTP_USER,
                "password": settings.EMAIL_SMTP_PASSWORD,
                "tls_mode": "starttls" if settings.EMAIL_SMTP_START_TLS else "none",
            },
            EmailSender(email=settings.EMAIL_SMTP_FROM),
        )
    raise ValueError("No email provider is configured. Please configure either Mailjet or SMTP settings.")


async def send_email(
    tenant_uuid: str,
    recipient_email: str,
    subject: str,
    body_html: str = "",
    body_plain: str = "",
    attachments: list[EmailAttachment] | None = None,
    connector: EmailConnectorModel | None = None,
) -> None:
    """
    Send an email using the configured email provider. Every email in the app goes through here, which is why the
    recipient allowlist is enforced here and nowhere else: a skipped email returns normally, so callers (crons that
    mark a reminder as sent, request handlers) behave exactly as if it had been delivered.

    Sends through the tenant's active EmailConnectorModel, or the env-configured platform default if it has none.
    A failing tenant connector raises - it deliberately does not fall back to the platform default, which would
    send from the wrong address and hide the misconfiguration. `connector` forces a specific (possibly inactive)
    connector; that's how the connector test email works.
    """
    if not is_recipient_allowed(recipient_email):
        logger.info(f"Not sending email '{subject}' to {recipient_email}: not in EMAIL_RECIPIENT_ALLOWLIST")
        return

    connector = connector or await EmailConnectorService.get_active(tenant_uuid)
    if connector:
        transport, credentials, sender = (
            get_email_transport(connector.provider),
            connector.credentials,
            connector_sender(connector),
        )
    else:
        transport, credentials, sender = get_default_route()

    await transport.send(
        credentials,
        sender,
        OutgoingEmail(
            recipient_email=recipient_email,
            subject=subject,
            body_html=body_html,
            body_plain=body_plain,
            attachments=list(attachments or []),
        ),
    )
