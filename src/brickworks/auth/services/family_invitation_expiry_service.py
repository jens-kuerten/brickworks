"""
Service for expiring stale family invitations.

This service provides a cronjob that periodically deletes still-pending invitations
whose join link has expired, per "if that runs out, the invitation is deleted".
"""

import logging
from datetime import timedelta

from brickworks.core import cron
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)


async def expire_stale_invitations() -> int:
    """
    Deletes still-PENDING FamilyInvitationModel rows whose linked VerificationModel
    (scope="family_invitation") has expired, along with that VerificationModel row itself.
    Returns the number of invitations deleted.
    """
    from brickworks.auth.models.family_invitation import FamilyInvitationModel, FamilyInvitationStatusEnum
    from brickworks.auth.models.verification import VerificationModel

    expired_verifications = await VerificationModel.get_list(
        where=(VerificationModel.scope == "family_invitation") & (VerificationModel.expires_at < now_utc()),
        tenant_uuid=None,
    )

    count = 0
    for verification in expired_verifications:
        if verification.value:
            invitation = await FamilyInvitationModel.get_by_uuid(verification.value)
            if invitation and invitation.status == FamilyInvitationStatusEnum.PENDING:
                await invitation.delete()
                count += 1
        await verification.delete()

    return count


@cron(timedelta(hours=1), timeout=timedelta(minutes=5))
async def expire_stale_invitations_cronjob() -> None:
    """
    Runs hourly and deletes pending family invitations whose join link has expired,
    so a stale invite can't be accepted after the fact.
    """
    logger.info("Starting family invitation expiry sweep")

    count = await expire_stale_invitations()

    if count > 0:
        logger.info(f"Expired {count} stale family invitations")
    else:
        logger.debug("No stale family invitations found")
