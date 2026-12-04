from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Self

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.auth.credentials import hash_password
from brickworks.common.env import settings
from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.core import db
from brickworks.core.constants import CoreSignals
from brickworks.core.models.base_dbmodel import Base
from brickworks.core.signals import signal


class UserStatusEnum(StrEnum):
    """
    Enum for user status.
    """

    ACTIVE = "active"
    INACTIVE = "inactive"
    BANNED = "banned"
    DELETED = "deleted"


class UserRoleModel(WithTenantBaseDBModel):
    __tablename__ = "bw_user_roles"

    user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"))
    role_name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    __table_args__ = (
        Index("idx_user_roles_lookup", "user_uuid", "role_name", "tenant_uuid"),
        UniqueConstraint("user_uuid", "role_name", "tenant_uuid", name="uq_user_roles_user_role_tenant"),
    )


class UserFlattenedRoleModel(Base):
    __tablename__ = "bw_user_flattened_roles"

    user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"), primary_key=True)
    role_name: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_uuid: Mapped[str] = mapped_column(
        ForeignKey("bw_tenants.uuid", ondelete="CASCADE"), nullable=False, primary_key=True
    )

    __table_args__ = (
        Index("idx_user_flattened_roles_by_role", "role_name", "tenant_uuid"),
        Index("idx_user_flattened_roles_by_user", "user_uuid", "tenant_uuid"),
    )

    @classmethod
    async def get_list_by_user_uuid(cls, user_uuid: str, tenant_uuid: str) -> Sequence[Self]:
        result = await db.session.execute(
            select(cls).where((cls.user_uuid == user_uuid) & (cls.tenant_uuid == tenant_uuid))
        )
        return result.scalars().all()

    @classmethod
    async def exists(cls, user_uuid: str, role_name: str, tenant_uuid: str) -> bool:
        result = await db.session.execute(
            select(cls)
            .where((cls.user_uuid == user_uuid) & (cls.role_name == role_name) & (cls.tenant_uuid == tenant_uuid))
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


class UserModel(WithTenantBaseDBModel):
    """
    User model representing a user in the system.

    To access the users roles use: await awaitable_attrs.roles
    """

    __tablename__ = "bw_users"

    name: Mapped[str] = mapped_column(String, nullable=False)  # full name e.g. "John Doe"
    given_name: Mapped[str] = mapped_column(String, nullable=False)
    family_name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str] = mapped_column(String, nullable=False, index=True)
    email_verified: Mapped[bool] = mapped_column(nullable=False, default=False)
    phone_number: Mapped[str] = mapped_column(String, nullable=False, default="")
    phone_number_verified: Mapped[bool] = mapped_column(nullable=False, default=False)
    locale: Mapped[str] = mapped_column(String, nullable=False, default="en")
    status: Mapped[UserStatusEnum] = mapped_column(String, nullable=False, default=UserStatusEnum.ACTIVE)
    timezone_str: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default=settings.USER_DEFAULT_TIMEZONE,
        server_default=settings.USER_DEFAULT_TIMEZONE,
        doc="The user's active timezone, used for displaying dates and times in the user's local timezone.",
    )
    timezone_str_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    hashed_password: Mapped[str | None] = mapped_column(String, nullable=True, default=None)

    family_uuid: Mapped[str | None] = mapped_column(
        ForeignKey("bw_families.uuid", ondelete="SET NULL"), nullable=True, index=True, default=None
    )

    __table_args__ = (UniqueConstraint("email", "tenant_uuid", name="uq_bw_users_email_tenant_uuid"),)

    @classmethod
    async def create(
        cls,
        *,
        given_name: str,
        family_name: str,
        tenant_uuid: str,
        email: str,
        name: str | None = None,
        email_verified: bool = False,
        phone_number: str = "",
        phone_number_verified: bool = False,
        locale: str = "en",
        password: str | None = None,
        status: UserStatusEnum = UserStatusEnum.ACTIVE,
    ) -> Self:
        hashed_password = None
        if password:
            hashed_password = hash_password(password)
        if not name:
            name = f"{given_name} {family_name}"
        user = cls(
            name=name,
            given_name=given_name,
            family_name=family_name,
            email=email,
            email_verified=email_verified,
            phone_number=phone_number,
            phone_number_verified=phone_number_verified,
            locale=locale,
            status=status,
            hashed_password=hashed_password,
            tenant_uuid=tenant_uuid,
        )
        await user.persist()
        await user._promote_to_superadmin()
        await signal.emit(CoreSignals.USER_CREATED, obj=user, ctx=None)
        return user

    async def _promote_to_superadmin(self) -> None:
        """
        Promote the user to superadmin if their email is in the SUPERADMINS list.
        """
        from brickworks.common.roles import ROLE_SUPERADMIN
        from brickworks.common.services.role_service import RoleService

        if self.email in settings.SUPERADMINS:
            await RoleService.assign_role(
                user_uuid=self.uuid,
                role_name=ROLE_SUPERADMIN.name,
                tenant_uuid=self.tenant_uuid,
            )

    async def get_effective_roles(self) -> Sequence[str]:
        """
        Get all effective roles for the user, including inherited roles.
        """
        flattened_roles = await UserFlattenedRoleModel.get_list_by_user_uuid(self.uuid, self.tenant_uuid)
        return [fr.role_name for fr in flattened_roles]

    async def get_assigned_roles(self) -> Sequence[str]:
        """
        Get all directly assigned roles for the user.
        """
        query = select(UserRoleModel.role_name).where(
            (UserRoleModel.user_uuid == self.uuid) & (UserRoleModel.tenant_uuid == self.tenant_uuid)
        )
        result = await db.session.execute(query)

        return result.scalars().all()

    async def has_role(self, role_name: str) -> bool:
        """
        Check if the user has a specific role (including inherited roles).
        """
        return await UserFlattenedRoleModel.exists(
            user_uuid=self.uuid, role_name=role_name, tenant_uuid=self.tenant_uuid
        )
