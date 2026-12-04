from fastapi import APIRouter, Depends

from brickworks.auth.schemas.auth_schemas import SendFamilyInvitationRequest
from brickworks.auth.services.family_invitation_service import (
    FamilyInvitationPreviewSchema,
    FamilyInvitationSchema,
    FamilyInvitationService,
)
from brickworks.common.dependencies.user import require_family_accounts_enabled, require_guardian
from brickworks.common.models.session_model import TokenSchema
from brickworks.common.models.user_model import UserModel

family_invitation_router = r = APIRouter(
    prefix="/family/invitations",
    tags=["family"],
    dependencies=[Depends(require_family_accounts_enabled)],
)


@r.post("/")
async def send_invitation(
    request: SendFamilyInvitationRequest, user: UserModel = Depends(require_guardian)
) -> FamilyInvitationSchema:
    return await FamilyInvitationService.send_invitation(
        inviter=user,
        given_name=request.given_name,
        family_name=request.family_name,
        email=request.email,
        as_dependent=request.as_dependent,
    )


@r.get("/")
async def list_pending_invitations(
    user: UserModel = Depends(require_guardian),
) -> list[FamilyInvitationSchema]:
    return await FamilyInvitationService.list_pending_invitations(user)


@r.post("/{invitation_uuid}/resend")
async def resend_invitation(invitation_uuid: str, user: UserModel = Depends(require_guardian)) -> None:
    await FamilyInvitationService.resend_invitation(guardian=user, invitation_uuid=invitation_uuid)


@r.get("/by-code/{code}")
async def get_invitation_preview(code: str) -> FamilyInvitationPreviewSchema:
    """
    Public - the recipient may not have an account/session yet. Read-only, does not
    consume the code, so the confirmation page can be safely reloaded before accepting.
    """
    return await FamilyInvitationService.get_invitation_preview(code)


@r.post("/by-code/{code}/accept")
async def accept_invitation(code: str) -> TokenSchema:
    """
    Public otherwise (no auth required to accept - the point is to establish one).
    Consumes the code; a second attempt with the same code fails.
    """
    return await FamilyInvitationService.accept_invitation(code)


@r.post("/by-code/{code}/decline")
async def decline_invitation(code: str) -> None:
    """
    Public otherwise, same as accept. Consumes the code without attaching the invitee
    to the family or minting a session - just marks the invitation declined.
    """
    await FamilyInvitationService.decline_invitation(code)
