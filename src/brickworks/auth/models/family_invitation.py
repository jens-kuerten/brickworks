from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel


class FamilyInvitationStatusEnum(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


class FamilyInvitationModel(WithTenantBaseDBModel, kw_only=True):
    __tablename__ = "bw_family_invitations"

    family_uuid: Mapped[str] = mapped_column(ForeignKey("bw_families.uuid", ondelete="CASCADE"), nullable=False)
    invited_user_uuid: Mapped[str] = mapped_column(ForeignKey("bw_users.uuid", ondelete="CASCADE"), nullable=False)
    as_dependent: Mapped[bool] = mapped_column(nullable=False)

    # snapshotted at invite time, so the confirmation page can say "X invited you" even
    # if the inviter's own name changes later
    invited_by_name: Mapped[str] = mapped_column(String, nullable=False)
    invited_by_email: Mapped[str | None] = mapped_column(String, nullable=True)

    status: Mapped[FamilyInvitationStatusEnum] = mapped_column(
        String, nullable=False, default=FamilyInvitationStatusEnum.PENDING
    )

    # when the invitation email was last (re)sent - drives the resend cooldown
    last_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
