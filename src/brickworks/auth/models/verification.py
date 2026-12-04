from datetime import datetime, timedelta
from secrets import token_hex
from typing import Self

from sqlalchemy import DateTime, String, and_, delete
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.core import db
from brickworks.utils.timeutils import now_utc


class VerificationModel(WithTenantBaseDBModel):
    __tablename__ = "bw_verifications"

    code: Mapped[str] = mapped_column(String, nullable=False, index=True)  # a single use code
    scope: Mapped[str] = mapped_column(String, nullable=False)  # e.g. session_refreshtoken or email_verification
    value: Mapped[str | None] = mapped_column(String, nullable=True)  # e.g. the session_uuid or email adress
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    one_time_use: Mapped[bool] = mapped_column(default=True, nullable=False, server_default="1")

    @classmethod
    async def create(
        cls,
        *,
        tenant_uuid: str,
        scope: str,
        value: str | None = None,
        code: str | None = None,
        ttl: timedelta = timedelta(minutes=10),
        one_time_use: bool = True,
    ) -> Self:
        if not code:
            code = token_hex(16)
        expires_at = now_utc() + ttl
        return await cls(
            scope=scope,
            value=value,
            code=code,
            expires_at=expires_at,
            tenant_uuid=tenant_uuid,
            one_time_use=one_time_use,
        ).persist()

    @classmethod
    async def verify_code(
        cls, *, tenant_uuid: str | None, code: str, scope: str | None = None, invalidate: bool = True
    ) -> Self | None:
        if scope:
            verification = await cls.get_one_or_none(
                where=(
                    and_(
                        cls.code == code,
                        cls.scope == scope,
                        cls.expires_at >= now_utc(),
                    )
                ),
                tenant_uuid=tenant_uuid,
            )
        else:
            verification = await cls.get_one_or_none(
                where=(and_(cls.code == code, cls.expires_at >= now_utc())),
                tenant_uuid=tenant_uuid,
            )
        if not verification:
            return None
        if invalidate and verification.one_time_use:
            await verification.delete()

        return verification

    @classmethod
    async def cleanup_expired(cls) -> None:
        await db.session.execute(delete(cls).where(cls.expires_at <= now_utc()))
