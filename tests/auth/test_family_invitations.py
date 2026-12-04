import re
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient

from brickworks.auth.exceptions import InvalidVerificationCode, PendingInvitationExistsException
from brickworks.auth.models.family_invitation import FamilyInvitationModel, FamilyInvitationStatusEnum
from brickworks.auth.models.verification import VerificationModel
from brickworks.auth.services.family_invitation_expiry_service import expire_stale_invitations
from brickworks.auth.services.family_invitation_service import FamilyInvitationService
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_DEPENDENT, ROLE_GUARDIAN
from brickworks.common.services.configuration_service import ConfigurationService
from brickworks.common.services.family_service import FamilyService
from brickworks.common.services.role_service import RoleService
from brickworks.core.exceptions import NotFoundException, RateLimitException
from brickworks.utils.timeutils import now_utc
from tests.brickworks.common.util import create_test_tenant, create_testuser, get_auth_headers


async def _enable_family_accounts(tenant_uuid: str) -> None:
    await ConfigurationService.set_configuration(
        tenant_uuid=tenant_uuid, key="bw_family_accounts_enabled", value="true"
    )


def _headers(auth_headers: dict[str, str]) -> dict[str, str]:
    headers = {"origin": "https://example.com"}
    headers.update(auth_headers)
    return headers


def _extract_code(mock_send_email: AsyncMock) -> str:
    body_html = mock_send_email.call_args.kwargs["body_html"]
    match = re.search(r"code=([a-zA-Z0-9-_]+)", body_html)
    assert match is not None
    return match.group(1)


async def test_invite_new_email_creates_placeholder_user_and_pending_invitation(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid)

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )

    invitation_model = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert invitation_model is not None
    assert invitation_model.status == FamilyInvitationStatusEnum.PENDING
    target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
    assert target is not None
    assert target.email == "kid@example.com"
    assert target.email_verified is False
    # not attached yet - only accepting the invitation attaches them
    assert target.family_uuid is None

    mock_send_email.assert_called_once()
    assert mock_send_email.call_args.kwargs["recipient_email"] == "kid@example.com"


async def test_invite_existing_email_reuses_user(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    existing = await create_testuser(tenant_uuid=tenant_uuid, first_name="Co", last_name="Guardian")
    assert existing.email is not None

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Co", family_name="Guardian", email=existing.email, as_dependent=False
    )

    assert invitation.invited_user_uuid == existing.uuid


async def test_invite_email_already_in_another_family_is_allowed(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    other_family_owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="Owner")
    await FamilyService.get_or_create_family(other_family_owner)
    assert other_family_owner.email is not None

    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter,
        given_name="Other",
        family_name="Owner",
        email=other_family_owner.email,
        as_dependent=False,
    )

    assert invitation.invited_user_uuid == other_family_owner.uuid
    # inviting doesn't move anyone by itself - only accepting does
    reloaded = await UserModel.get_by_uuid(other_family_owner.uuid)
    assert reloaded is not None
    assert reloaded.family_uuid != inviter.family_uuid


async def test_invite_rejects_second_pending_invitation_from_same_family(mock_send_email: AsyncMock) -> None:
    """
    Same family sending a target two simultaneously-PENDING invitations is what's blocked -
    it's both the invite-spam throttle for a single family (send_invitation has no other rate
    limit, unlike resend_invitation) and what stops the target from accepting both and ending
    up attach_member-ed twice with different as_dependent values.
    """
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    await FamilyInvitationService.send_invitation(
        inviter=inviter,
        given_name="New",
        family_name="Person",
        email="new-person@example.com",
        as_dependent=True,
    )

    with pytest.raises(PendingInvitationExistsException):
        await FamilyInvitationService.send_invitation(
            inviter=inviter,
            given_name="New",
            family_name="Person",
            email="new-person@example.com",
            as_dependent=False,
        )


async def test_invite_allows_pending_invitations_from_two_different_families(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    first_inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="First", last_name="Guardian")
    second_inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Second", last_name="Guardian")

    first_invitation = await FamilyInvitationService.send_invitation(
        inviter=first_inviter,
        given_name="New",
        family_name="Person",
        email="new-person@example.com",
        as_dependent=True,
    )
    # should not raise - a different family inviting the same target is a separate invitation
    second_invitation = await FamilyInvitationService.send_invitation(
        inviter=second_inviter,
        given_name="New",
        family_name="Person",
        email="new-person@example.com",
        as_dependent=True,
    )

    assert first_invitation.invited_user_uuid == second_invitation.invited_user_uuid
    assert first_invitation.uuid != second_invitation.uuid


async def test_accept_invitation_attaches_verifies_and_logs_in(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )
    code = _extract_code(mock_send_email)

    preview = await FamilyInvitationService.get_invitation_preview(code)
    assert preview.invited_by_name == inviter.name
    assert preview.invited_by_email == inviter.email
    assert preview.as_dependent is True

    token = await FamilyInvitationService.accept_invitation(code)
    assert token.access_token

    target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
    assert target is not None
    assert target.email_verified is True
    assert target.family_uuid == inviter.family_uuid
    assert await target.has_role(ROLE_DEPENDENT.name)

    reloaded_invitation = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert reloaded_invitation is not None
    assert reloaded_invitation.status == FamilyInvitationStatusEnum.ACCEPTED

    # the code is single-use
    with pytest.raises(InvalidVerificationCode):
        await FamilyInvitationService.accept_invitation(code)


async def test_accept_invitation_as_parent_grants_guardian_role(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Co", family_name="Guardian", email="co@example.com", as_dependent=False
    )
    code = _extract_code(mock_send_email)
    await FamilyInvitationService.accept_invitation(code)

    target = await UserModel.get_one_or_none(where=UserModel.email == "co@example.com", tenant_uuid=tenant_uuid)
    assert target is not None
    assert await target.has_role(ROLE_GUARDIAN.name)
    assert not await target.has_role(ROLE_DEPENDENT.name)


async def test_accept_invitation_rejects_invalid_code() -> None:
    with pytest.raises(InvalidVerificationCode):
        await FamilyInvitationService.accept_invitation("not-a-real-code")


async def test_decline_invitation_marks_declined_without_attaching(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )
    code = _extract_code(mock_send_email)

    await FamilyInvitationService.decline_invitation(code)

    reloaded_invitation = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert reloaded_invitation is not None
    assert reloaded_invitation.status == FamilyInvitationStatusEnum.DECLINED

    target = await UserModel.get_by_uuid(invitation.invited_user_uuid)
    assert target is not None
    assert target.family_uuid is None
    assert target.email_verified is False

    # the code is single-use - a second decline (or accept) attempt fails
    with pytest.raises(InvalidVerificationCode):
        await FamilyInvitationService.decline_invitation(code)
    with pytest.raises(InvalidVerificationCode):
        await FamilyInvitationService.accept_invitation(code)


async def test_decline_invitation_rejects_invalid_code() -> None:
    with pytest.raises(InvalidVerificationCode):
        await FamilyInvitationService.decline_invitation("not-a-real-code")


async def test_send_invitation_via_api_requires_guardian(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    dependent = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=dependent.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_DEPENDENT.name)
    headers = _headers(await get_auth_headers(dependent))

    response = await client.post(
        "/family/invitations/",
        json={"given_name": "X", "family_name": "Y", "email": "x@example.com", "as_dependent": True},
        headers=headers,
    )
    assert response.status_code == 403


async def test_expire_stale_invitations_deletes_expired_pending_invitation(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    inviter = await create_testuser(tenant_uuid=tenant_uuid)

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="expired@example.com", as_dependent=True
    )
    verification = await VerificationModel.get_one_or_none(
        where=(VerificationModel.scope == "family_invitation") & (VerificationModel.value == invitation.uuid),
        tenant_uuid=None,
    )
    assert verification is not None
    verification.expires_at = now_utc() - timedelta(days=1)
    await verification.persist()

    count = await expire_stale_invitations()

    assert count == 1
    assert await FamilyInvitationModel.get_by_uuid(invitation.uuid) is None
    assert await VerificationModel.get_by_uuid(verification.uuid) is None


async def test_expire_stale_invitations_leaves_live_invitations_alone(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    inviter = await create_testuser(tenant_uuid=tenant_uuid)

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="live@example.com", as_dependent=True
    )

    count = await expire_stale_invitations()

    assert count == 0
    assert await FamilyInvitationModel.get_by_uuid(invitation.uuid) is not None


async def test_list_pending_invitations_excludes_accepted(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    pending_invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="pending@example.com", as_dependent=True
    )
    await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Co", family_name="Guardian", email="accepted@example.com", as_dependent=False
    )
    accepted_code = _extract_code(mock_send_email)
    await FamilyInvitationService.accept_invitation(accepted_code)

    listed = await FamilyInvitationService.list_pending_invitations(inviter)

    assert len(listed) == 1
    assert listed[0].uuid == pending_invitation.uuid
    assert listed[0].email == "pending@example.com"
    assert listed[0].as_dependent is True
    assert listed[0].resend_available_at > now_utc()


async def test_resend_invitation_respects_cooldown(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )
    assert mock_send_email.call_count == 1

    with pytest.raises(RateLimitException):
        await FamilyInvitationService.resend_invitation(guardian=inviter, invitation_uuid=invitation.uuid)
    assert mock_send_email.call_count == 1


async def test_resend_invitation_succeeds_after_cooldown(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )
    invitation_model = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert invitation_model is not None
    invitation_model.last_sent_at = now_utc() - timedelta(hours=1)
    await invitation_model.persist()
    original_last_sent_at = invitation_model.last_sent_at

    await FamilyInvitationService.resend_invitation(guardian=inviter, invitation_uuid=invitation.uuid)

    assert mock_send_email.call_count == 2
    reloaded = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert reloaded is not None
    assert reloaded.last_sent_at > original_last_sent_at


async def test_resend_invitation_rejects_invitation_outside_own_family(mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    other_guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="Guardian")

    invitation = await FamilyInvitationService.send_invitation(
        inviter=inviter, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )

    with pytest.raises(NotFoundException):
        await FamilyInvitationService.resend_invitation(guardian=other_guardian, invitation_uuid=invitation.uuid)


async def test_full_invitation_flow_via_api(client: AsyncClient, mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    headers = _headers(await get_auth_headers(inviter))

    response = await client.post(
        "/family/invitations/",
        json={"given_name": "Kid", "family_name": "One", "email": "kid2@example.com", "as_dependent": True},
        headers=headers,
    )
    assert response.status_code == 200
    code = _extract_code(mock_send_email)

    response = await client.get(f"/family/invitations/by-code/{code}", headers={"origin": "https://example.com"})
    assert response.status_code == 200
    assert response.json()["as_dependent"] is True

    response = await client.post(
        f"/family/invitations/by-code/{code}/accept", headers={"origin": "https://example.com"}
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


async def test_decline_invitation_via_api(client: AsyncClient, mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    inviter = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    headers = _headers(await get_auth_headers(inviter))

    response = await client.post(
        "/family/invitations/",
        json={"given_name": "Kid", "family_name": "One", "email": "kid3@example.com", "as_dependent": True},
        headers=headers,
    )
    assert response.status_code == 200
    code = _extract_code(mock_send_email)

    response = await client.post(
        f"/family/invitations/by-code/{code}/decline", headers={"origin": "https://example.com"}
    )
    assert response.status_code == 200

    response = await client.get(f"/family/invitations/by-code/{code}", headers={"origin": "https://example.com"})
    assert response.status_code == 401
