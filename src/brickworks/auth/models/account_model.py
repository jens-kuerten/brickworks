from datetime import datetime
from typing import Self

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel


class AccountModel(WithTenantBaseDBModel):
    __tablename__ = "bw_accounts"

    user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    provider_account_uuid: Mapped[str] = mapped_column(String, nullable=False)
    refresh_token: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    refresh_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    access_token: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    token_type: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    scope: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    id_token: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    session_state: Mapped[str | None] = mapped_column(String, nullable=True, default=None)

    @classmethod
    async def create(
        cls,
        *,
        user_uuid: str,
        provider: str,
        provider_account_uuid: str,
        tenant_uuid: str,
    ) -> Self:
        account = cls(
            user_uuid=user_uuid,
            provider=provider,
            provider_account_uuid=provider_account_uuid,
            tenant_uuid=tenant_uuid,
        )
        await account.persist()
        return account
