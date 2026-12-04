import logging
from datetime import datetime, timedelta
from secrets import token_urlsafe

from sqlalchemy import DateTime, ForeignKey, String, select
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.constants import JWT_SCOPE, REFRESH_JWT_SCOPE
from brickworks.common.env import settings
from brickworks.common.exceptions import UnauthorizedException
from brickworks.common.jwt import generate_jwt, validate_jwt
from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.core import db
from brickworks.core.schemas.base_schema import BaseSchema
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)


class TokenSchema(BaseSchema):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str = "bearer"


class AuthSessionModel(WithTenantBaseDBModel):
    """
    A login session. Refresh tokens are JWTs (scope REFRESH_JWT_SCOPE) carrying the session uuid
    and a random `jti`; the session stores only the jti of its current and previous refresh token.
    The signature proves a token was issued by us, so a token for this session whose jti is neither
    current nor previous-within-grace is a rotated-out token being reused - see from_refresh_token().
    """

    __tablename__ = "bw_auth_sessions"
    user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    refresh_token_id: Mapped[str] = mapped_column(String, nullable=False)
    previous_refresh_token_id: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    previous_refresh_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    @classmethod
    async def create(cls, user_uuid: str, tenant_uuid: str) -> "AuthSessionModel":
        """
        Create a new session for a user.
        """
        expires_at = now_utc() + timedelta(days=settings.SESSION_DURATION_DAYS)
        session = AuthSessionModel(
            user_uuid=user_uuid, expires_at=expires_at, tenant_uuid=tenant_uuid, refresh_token_id=token_urlsafe(32)
        )
        await session.persist()
        return session

    @classmethod
    async def from_refresh_token(cls, refresh_token: str) -> tuple["AuthSessionModel", bool]:
        """
        Resolve a refresh token to its (row-locked) session. Returns (session, is_previous_token).

        Reusing a rotated-out refresh token after the grace period means it was most likely copied
        by someone else, and we can't tell whether the caller is the user or the attacker - so the
        session is revoked for both. Raises UnauthorizedException for any token that can't be used.
        """
        payload = validate_jwt(refresh_token, required_scopes=[REFRESH_JWT_SCOPE])
        session_uuid, tenant_uuid, jti = payload.get("session_uuid"), payload.get("tenant_uuid"), payload.get("jti")
        if not session_uuid or not tenant_uuid or not jti:
            raise UnauthorizedException

        # Lock the row so concurrent refreshes with the same token rotate it only once
        stmt = (
            select(AuthSessionModel)
            .where((AuthSessionModel.uuid == str(session_uuid)) & (AuthSessionModel.tenant_uuid == str(tenant_uuid)))
            .with_for_update()
        )
        session = (await db.session.execute(stmt)).unique().scalars().one_or_none()
        if not session:
            raise UnauthorizedException

        if jti == session.refresh_token_id:
            return session, False
        if (
            jti == session.previous_refresh_token_id
            and session.previous_refresh_token_expires_at
            and session.previous_refresh_token_expires_at > now_utc()
        ):
            return session, True

        logger.warning(
            "Refresh token reuse detected for session %s (user %s), revoking the session",
            session.uuid,
            session.user_uuid,
        )
        await session.delete()
        db.commit_despite_error_response()
        raise UnauthorizedException

    async def _generate_refresh_token(self) -> str:
        return await generate_jwt(
            scopes=[REFRESH_JWT_SCOPE],
            sub=self.user_uuid,
            session_uuid=self.uuid,
            tenant_uuid=self.tenant_uuid,
            jti=self.refresh_token_id,
            ttl=self.expires_at - now_utc(),
        )

    async def get_token(self, is_previous_token: bool = False) -> TokenSchema:
        ttl = timedelta(
            minutes=settings.SESSION_TTL_MINUTES,
        )
        access_token = await generate_jwt(
            scopes=[JWT_SCOPE], sub=self.user_uuid, session_uuid=self.uuid, tenant_uuid=self.tenant_uuid, ttl=ttl
        )

        # If using previous token during grace period, don't rotate
        if is_previous_token:
            # Return a token for the current refresh token id (not the previous one)
            return TokenSchema(
                access_token=access_token,
                refresh_token=await self._generate_refresh_token(),
                expires_in=int(ttl.total_seconds()),
            )

        # Rotate the refresh token
        self.previous_refresh_token_id = self.refresh_token_id
        self.refresh_token_id = token_urlsafe(32)
        # Grace period of 10 seconds, to prevent race conditions on the client
        self.previous_refresh_token_expires_at = now_utc() + timedelta(
            seconds=settings.REFRESH_TOKEN_GRACE_PERIOD_SECONDS
        )
        self.expires_at = now_utc() + timedelta(days=settings.SESSION_DURATION_DAYS)
        await self.persist()
        return TokenSchema(
            access_token=access_token,
            refresh_token=await self._generate_refresh_token(),
            expires_in=int(ttl.total_seconds()),
        )
