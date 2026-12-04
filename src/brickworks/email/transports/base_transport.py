from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from brickworks.email.schemas import EmailAttachment


@dataclass
class EmailSender:
    """Who an email is from. For the env-configured default SMTP transport `email` can be a full
    "Name <address>" header value (that's what EMAIL_SMTP_FROM has always held), so `name` is optional."""

    email: str
    name: str | None = None
    reply_to: str | None = None


@dataclass
class OutgoingEmail:
    recipient_email: str
    subject: str
    body_html: str = ""
    body_plain: str = ""
    attachments: list[EmailAttachment] = field(default_factory=list)


class EmailTransportBase(ABC):
    """
    A way of delivering email (Mailjet's API, an SMTP server). Stateless: credentials and sender are passed in on
    every call, so the same instance serves the env-configured platform default and every tenant's own connector.
    """

    name: str
    # Credential fields that aren't secrets (an SMTP host, port, username) and are handed back to the admin UI as-is,
    # so an edit form can show the current value instead of only "this field is set".
    public_credential_fields: frozenset[str] = frozenset()

    @classmethod
    @abstractmethod
    def required_credential_fields(cls) -> set[str]:
        """Credential dict keys that must be present and non-empty for this transport."""

    @classmethod
    def optional_credential_fields(cls) -> set[str]:
        return set()

    @classmethod
    def validate_credentials_shape(cls, credentials: dict) -> None:
        """Raises ValueError if a required field is missing or a field isn't a string. No network calls."""
        for field_name in cls.required_credential_fields():
            value = credentials.get(field_name)
            if not value or not isinstance(value, str):
                raise ValueError(f"Missing or empty required credential field: '{field_name}'")
        allowed = cls.required_credential_fields() | cls.optional_credential_fields()
        unknown = set(credentials) - allowed
        if unknown:
            raise ValueError(f"Unknown credential field(s): {', '.join(sorted(unknown))}")

    @abstractmethod
    async def send(self, credentials: dict, sender: EmailSender, email: OutgoingEmail) -> None:
        """Deliver the email. Raises SendingEmailFailedException on failure."""

    @abstractmethod
    async def verify(self, credentials: dict, sender: EmailSender) -> None:
        """
        Check against the live provider that these credentials work and may send as `sender`.
        Raises InvalidEmailCredentialsException with a message meant for the admin entering them.
        """
