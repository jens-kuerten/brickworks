from sqlalchemy import Boolean, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.core.models.encrypted_type import EncryptedJSON


class EmailConnectorModel(WithTenantBaseDBModel):
    """
    A tenant's own way of sending email (their Mailjet account, their SMTP server). A tenant without an active
    connector sends through the env-configured platform default - see brickworks.email.email.send_email.

    One row per provider rather than one per tenant: the active row is what sends transactional email, but a
    tenant can e.g. send through their own SMTP server and still keep a (then inactive) Mailjet connector around
    for contact sync. At most one connector per tenant is active, enforced by a partial unique index.
    """

    __tablename__ = "bw_email_connectors"

    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    from_email: Mapped[str] = mapped_column(String, nullable=False)
    from_name: Mapped[str] = mapped_column(String, nullable=False)
    reply_to_email: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    credentials: Mapped[dict] = mapped_column(EncryptedJSON, nullable=False, default_factory=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "provider", name="uq_bw_email_connector_tenant_provider"),
        Index(
            "uq_bw_email_connector_tenant_active",
            "tenant_uuid",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )
