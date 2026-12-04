from datetime import datetime, timedelta

from brickworks.auth.brickconfig import BrickworksAuth
from brickworks.auth.env import settings
from brickworks.auth.exceptions import InvalidVerificationCode, PendingInvitationExistsException
from brickworks.auth.models.family_invitation import FamilyInvitationModel, FamilyInvitationStatusEnum
from brickworks.auth.models.verification import VerificationModel
from brickworks.common.models.family_model import FamilyModel
from brickworks.common.models.session_model import AuthSessionModel, TokenSchema
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.services.family_service import FamilyService
from brickworks.config import get_brick
from brickworks.core.env import settings as core_settings
from brickworks.core.exceptions import NotFoundException, RateLimitException
from brickworks.core.schemas.base_schema import BaseSchema
from brickworks.email.emailrenderer import send_email_with_template
from brickworks.utils.timeutils import now_utc


def _tenant_link(tenant: TenantModel, route: str, **query: str) -> str:
    scheme = "https" if core_settings.USE_HTTPS else "http"
    link = f"{scheme}://{tenant.domain}/{route.strip('/')}"
    if query:
        link += "?" + "&".join(f"{key}={value}" for key, value in query.items())
    return link


class FamilyInvitationPreviewSchema(BaseSchema):
    invited_by_name: str
    invited_by_email: str | None
    as_dependent: bool


class FamilyInvitationSchema(BaseSchema):
    uuid: str
    invited_user_uuid: str
    given_name: str
    family_name: str
    email: str
    as_dependent: bool
    resend_available_at: datetime


class FamilyInvitationService:
    @staticmethod
    def _to_schema(invitation: FamilyInvitationModel, target: UserModel) -> FamilyInvitationSchema:
        cooldown = timedelta(minutes=settings.FAMILY_INVITATION_RESEND_COOLDOWN_MINUTES)
        return FamilyInvitationSchema(
            uuid=invitation.uuid,
            invited_user_uuid=target.uuid,
            given_name=target.given_name,
            family_name=target.family_name,
            email=target.email,
            as_dependent=invitation.as_dependent,
            resend_available_at=invitation.last_sent_at + cooldown,
        )

    @staticmethod
    async def _send_invitation_email(invitation: FamilyInvitationModel, target: UserModel) -> None:
        tenant = await TenantModel.get_one_or_none(where=TenantModel.uuid == invitation.tenant_uuid)
        if not tenant:
            raise ValueError(f"Tenant {invitation.tenant_uuid} not found!")

        verification = await VerificationModel.create(
            tenant_uuid=invitation.tenant_uuid,
            scope="family_invitation",
            value=invitation.uuid,
            ttl=timedelta(days=settings.FAMILY_INVITATION_TTL_DAYS),
        )
        brick = get_brick(BrickworksAuth)
        join_link = _tenant_link(tenant, brick.family_invitation_route, code=verification.code)

        await send_email_with_template(
            user=target,
            template_name="bw_family_invitation.jinja2",
            context={
                "inviter_name": invitation.invited_by_name,
                "as_dependent": invitation.as_dependent,
                "join_link": join_link,
            },
        )

    @staticmethod
    async def send_invitation(
        inviter: UserModel, given_name: str, family_name: str, email: str, as_dependent: bool
    ) -> FamilyInvitationSchema:
        family = await FamilyService.get_or_create_family(inviter)

        # Deliberately allows inviting someone who already belongs to a different family -
        # accepting the invitation moves them into this one (see FamilyService.attach_member).
        target = await UserModel.get_one_or_none(where=UserModel.email == email, tenant_uuid=inviter.tenant_uuid)
        if not target:
            target = await UserModel.create(
                given_name=given_name,
                family_name=family_name,
                email=email,
                password=None,
                email_verified=False,
                tenant_uuid=inviter.tenant_uuid,
            )

        # Scoped per-family (not globally) so that two different families can each have a
        # pending invitation out to the same target at once - the target simply resolves that
        # by accepting whichever one they want. Within one family, this is what throttles
        # invite spam - send_invitation itself has no other rate limit, only resend_invitation
        # does - and it's also what stops a target from accepting two pending invitations from
        # the same family and stacking both the GUARDIAN and DEPENDENT roles instead of one
        # replacing the other.
        existing_pending = await FamilyInvitationModel.get_one_or_none(
            where=(FamilyInvitationModel.invited_user_uuid == target.uuid)
            & (FamilyInvitationModel.family_uuid == family.uuid)
            & (FamilyInvitationModel.status == FamilyInvitationStatusEnum.PENDING),
            tenant_uuid=inviter.tenant_uuid,
        )
        if existing_pending:
            raise PendingInvitationExistsException("This person already has a pending family invitation.")

        invitation = FamilyInvitationModel(
            tenant_uuid=inviter.tenant_uuid,
            family_uuid=family.uuid,
            invited_user_uuid=target.uuid,
            as_dependent=as_dependent,
            invited_by_name=inviter.name,
            invited_by_email=inviter.email,
            status=FamilyInvitationStatusEnum.PENDING,
            last_sent_at=now_utc(),
        )
        await invitation.persist()

        await FamilyInvitationService._send_invitation_email(invitation, target)

        return FamilyInvitationService._to_schema(invitation, target)

    @staticmethod
    async def list_pending_invitations(guardian: UserModel) -> list[FamilyInvitationSchema]:
        if not guardian.family_uuid:
            return []

        invitations = await FamilyInvitationModel.get_list(
            where=(
                (FamilyInvitationModel.family_uuid == guardian.family_uuid)
                & (FamilyInvitationModel.status == FamilyInvitationStatusEnum.PENDING)
            ),
            tenant_uuid=guardian.tenant_uuid,
        )

        result = []
        for invitation in invitations:
            target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
            if not target:
                continue
            result.append(FamilyInvitationService._to_schema(invitation, target))
        return result

    @staticmethod
    async def resend_invitation(guardian: UserModel, invitation_uuid: str) -> None:
        invitation = await FamilyInvitationModel.get_one_or_none(
            where=FamilyInvitationModel.uuid == invitation_uuid, tenant_uuid=guardian.tenant_uuid
        )
        if (
            not invitation
            or invitation.family_uuid != guardian.family_uuid
            or invitation.status != FamilyInvitationStatusEnum.PENDING
        ):
            raise NotFoundException("Invitation not found.")

        cooldown = timedelta(minutes=settings.FAMILY_INVITATION_RESEND_COOLDOWN_MINUTES)
        if now_utc() < invitation.last_sent_at + cooldown:
            raise RateLimitException("Please wait before resending this invitation.")

        target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
        if not target:
            raise NotFoundException("Invitation not found.")

        await FamilyInvitationService._send_invitation_email(invitation, target)

        invitation.last_sent_at = now_utc()
        await invitation.persist()

    @staticmethod
    async def get_invitation_preview(code: str) -> FamilyInvitationPreviewSchema:
        verification = await VerificationModel.verify_code(
            tenant_uuid=None, code=code, scope="family_invitation", invalidate=False
        )
        if not verification or not verification.value:
            raise InvalidVerificationCode

        invitation = await FamilyInvitationModel.get_by_uuid(verification.value)
        if not invitation or invitation.status != FamilyInvitationStatusEnum.PENDING:
            raise InvalidVerificationCode

        return FamilyInvitationPreviewSchema(
            invited_by_name=invitation.invited_by_name,
            invited_by_email=invitation.invited_by_email,
            as_dependent=invitation.as_dependent,
        )

    @staticmethod
    async def decline_invitation(code: str) -> None:
        verification = await VerificationModel.verify_code(
            tenant_uuid=None, code=code, scope="family_invitation", invalidate=True
        )
        if not verification or not verification.value:
            raise InvalidVerificationCode

        invitation = await FamilyInvitationModel.get_by_uuid(verification.value)
        if not invitation or invitation.status != FamilyInvitationStatusEnum.PENDING:
            raise InvalidVerificationCode

        invitation.status = FamilyInvitationStatusEnum.DECLINED
        await invitation.persist()

    @staticmethod
    async def accept_invitation(code: str) -> TokenSchema:
        verification = await VerificationModel.verify_code(
            tenant_uuid=None, code=code, scope="family_invitation", invalidate=True
        )
        if not verification or not verification.value:
            raise InvalidVerificationCode

        invitation = await FamilyInvitationModel.get_by_uuid(verification.value)
        if not invitation or invitation.status != FamilyInvitationStatusEnum.PENDING:
            raise InvalidVerificationCode

        family = await FamilyModel.get_by_uuid(invitation.family_uuid)
        target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
        if not family or not target:
            raise InvalidVerificationCode

        target.email_verified = True
        await target.persist()

        await FamilyService.attach_member(family, target, as_dependent=invitation.as_dependent)

        invitation.status = FamilyInvitationStatusEnum.ACCEPTED
        await invitation.persist()

        session = await AuthSessionModel.create(user_uuid=target.uuid, tenant_uuid=target.tenant_uuid)
        return await session.get_token()
