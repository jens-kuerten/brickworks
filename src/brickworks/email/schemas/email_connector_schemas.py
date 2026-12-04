from typing import Self

from pydantic import EmailStr, field_validator

from brickworks.core.schemas.base_schema import BaseSchema
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.transports import TRANSPORTS, get_email_transport


class EmailConnectorSenderSchema(BaseSchema):
    """Always replaced as a whole on update, so a null `reply_to_email` unambiguously means "no reply-to"."""

    from_email: EmailStr
    from_name: str
    reply_to_email: EmailStr | None = None


class EmailConnectorSchema(BaseSchema):
    uuid: str
    provider: str
    sender: EmailConnectorSenderSchema
    is_active: bool
    configured_fields: list[str]
    public_credentials: dict[str, str]

    @classmethod
    def from_model(cls, connector: EmailConnectorModel) -> Self:
        # Never expose secret credential values, only which fields are set.
        public_fields = get_email_transport(connector.provider).public_credential_fields
        return cls(
            uuid=connector.uuid,
            provider=connector.provider,
            sender=EmailConnectorSenderSchema(
                from_email=connector.from_email,
                from_name=connector.from_name,
                reply_to_email=connector.reply_to_email,
            ),
            is_active=connector.is_active,
            configured_fields=sorted(connector.credentials.keys()),
            public_credentials={k: v for k, v in connector.credentials.items() if k in public_fields},
        )


class EmailConnectorCreateRequest(BaseSchema):
    provider: str
    credentials: dict[str, str]
    sender: EmailConnectorSenderSchema
    is_active: bool = True

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, v: str) -> str:
        if v not in TRANSPORTS:
            raise ValueError(f"Unknown provider '{v}'. Must be one of: {', '.join(sorted(TRANSPORTS))}")
        return v


class EmailConnectorUpdateRequest(BaseSchema):
    # Merged into the stored credentials, see EmailConnectorService.update
    credentials: dict[str, str] | None = None
    sender: EmailConnectorSenderSchema | None = None
    is_active: bool | None = None
