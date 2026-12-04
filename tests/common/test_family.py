import pytest
from httpx import AsyncClient

from brickworks.common.dependencies.user import require_family_accounts_enabled, require_guardian
from brickworks.common.exceptions import ForbiddenException
from brickworks.common.models.family_model import FamilyModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_DEPENDENT, ROLE_GUARDIAN
from brickworks.common.services.configuration_service import ConfigurationService
from brickworks.common.services.family_service import FamilyService
from brickworks.common.services.role_service import RoleService
from brickworks.core.exceptions import NotFoundException
from tests.brickworks.common.util import (
    create_attached_dependent,
    create_test_tenant,
    create_testuser,
    get_auth_headers,
)


async def _enable_family_accounts(tenant_uuid: str) -> None:
    await ConfigurationService.set_configuration(
        tenant_uuid=tenant_uuid, key="bw_family_accounts_enabled", value="true"
    )


def _headers(auth_headers: dict[str, str]) -> dict[str, str]:
    headers = {"origin": "https://example.com"}
    headers.update(auth_headers)
    return headers


async def test_family_accounts_disabled_by_default() -> None:
    tenant_uuid = await create_test_tenant()
    tenant = await TenantModel.get_by_uuid(tenant_uuid)
    assert tenant is not None

    with pytest.raises(NotFoundException):
        await require_family_accounts_enabled(tenant=tenant)


async def test_family_accounts_can_be_enabled_per_tenant() -> None:
    tenant_uuid = await create_test_tenant()
    tenant = await TenantModel.get_by_uuid(tenant_uuid)
    assert tenant is not None

    await ConfigurationService.set_configuration(
        tenant_uuid=tenant_uuid, key="bw_family_accounts_enabled", value="true"
    )

    # should not raise
    await require_family_accounts_enabled(tenant=tenant)


async def test_family_accounts_toggle_is_per_tenant() -> None:
    enabled_tenant_uuid = await create_test_tenant(name="enabled-tenant", domain="enabled.example.com")
    disabled_tenant_uuid = await create_test_tenant(name="disabled-tenant", domain="disabled.example.com")

    await ConfigurationService.set_configuration(
        tenant_uuid=enabled_tenant_uuid, key="bw_family_accounts_enabled", value="true"
    )

    enabled_tenant = await TenantModel.get_by_uuid(enabled_tenant_uuid)
    disabled_tenant = await TenantModel.get_by_uuid(disabled_tenant_uuid)
    assert enabled_tenant is not None
    assert disabled_tenant is not None

    await require_family_accounts_enabled(tenant=enabled_tenant)
    with pytest.raises(NotFoundException):
        await require_family_accounts_enabled(tenant=disabled_tenant)


async def test_user_can_be_linked_to_a_family() -> None:
    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid)
    family = FamilyModel(tenant_uuid=tenant_uuid)
    await family.persist()

    guardian.family_uuid = family.uuid
    await guardian.persist()

    reloaded = await UserModel.get_by_uuid(guardian.uuid)
    assert reloaded is not None
    assert reloaded.family_uuid == family.uuid


async def test_require_guardian_rejects_dependent_role() -> None:
    tenant_uuid = await create_test_tenant()
    dependent = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=dependent.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_DEPENDENT.name)

    with pytest.raises(ForbiddenException):
        await require_guardian(user=dependent)


async def test_require_guardian_allows_non_dependent() -> None:
    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid)

    result = await require_guardian(user=guardian)
    assert result.uuid == guardian.uuid


async def test_starting_a_family_grants_guardian_role() -> None:
    tenant_uuid = await create_test_tenant()
    inviter = await create_testuser(tenant_uuid=tenant_uuid)
    assert not await inviter.has_role(ROLE_GUARDIAN.name)

    await FamilyService.get_or_create_family(inviter)

    assert await inviter.has_role(ROLE_GUARDIAN.name)


async def test_attach_member_as_non_dependent_grants_guardian_role() -> None:
    tenant_uuid = await create_test_tenant()
    owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="Owner", last_name="One")
    family = await FamilyService.get_or_create_family(owner)
    co_guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Co", last_name="Guardian")

    await FamilyService.attach_member(family, co_guardian, as_dependent=False)

    assert await co_guardian.has_role(ROLE_GUARDIAN.name)
    assert not await co_guardian.has_role(ROLE_DEPENDENT.name)


async def test_attach_member_switches_family_and_replaces_role() -> None:
    tenant_uuid = await create_test_tenant()
    old_owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="Old", last_name="Owner")
    old_family = await FamilyService.get_or_create_family(old_owner)
    co_guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Co", last_name="Guardian")
    await FamilyService.attach_member(old_family, co_guardian, as_dependent=False)
    assert await co_guardian.has_role(ROLE_GUARDIAN.name)

    new_owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="New", last_name="Owner")
    new_family = await FamilyService.get_or_create_family(new_owner)

    await FamilyService.attach_member(new_family, co_guardian, as_dependent=True)

    assert co_guardian.family_uuid == new_family.uuid
    assert await co_guardian.has_role(ROLE_DEPENDENT.name)
    assert not await co_guardian.has_role(ROLE_GUARDIAN.name)

    # old family still has its original owner as guardian - no promotion needed
    old_owner_reloaded = await UserModel.get_by_uuid(old_owner.uuid)
    assert old_owner_reloaded is not None
    assert old_owner_reloaded.family_uuid == old_family.uuid
    assert await old_owner_reloaded.has_role(ROLE_GUARDIAN.name)


async def test_attach_member_promotes_remaining_members_when_last_guardian_switches() -> None:
    tenant_uuid = await create_test_tenant()
    owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="Sole", last_name="Guardian")
    old_family = await FamilyService.get_or_create_family(owner)
    dependent_one = await create_attached_dependent(owner, first_name="Kid", last_name="One")
    dependent_two = await create_attached_dependent(owner, first_name="Kid", last_name="Two")

    new_owner = await create_testuser(tenant_uuid=tenant_uuid, first_name="New", last_name="Owner")
    new_family = await FamilyService.get_or_create_family(new_owner)

    # the only guardian of old_family switches into new_family
    await FamilyService.attach_member(new_family, owner, as_dependent=True)

    assert owner.family_uuid == new_family.uuid
    assert await owner.has_role(ROLE_DEPENDENT.name)
    assert not await owner.has_role(ROLE_GUARDIAN.name)

    for dependent in (dependent_one, dependent_two):
        reloaded = await UserModel.get_by_uuid(dependent.uuid)
        assert reloaded is not None
        assert reloaded.family_uuid == old_family.uuid
        assert await reloaded.has_role(ROLE_GUARDIAN.name)
        assert not await reloaded.has_role(ROLE_DEPENDENT.name)


async def test_resolve_booking_beneficiary_accepts_attached_member() -> None:
    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    dependent = await create_attached_dependent(guardian)

    resolved = await FamilyService.resolve_booking_beneficiary(dependent.uuid, guardian)
    assert resolved.uuid == dependent.uuid


async def test_resolve_booking_beneficiary_accepts_pending_invitee() -> None:
    # Booking a class shouldn't require the invitee to have already accepted - checkout
    # would otherwise be stuck waiting on a confirmation email.
    from brickworks.auth.services.family_invitation_service import FamilyInvitationService

    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    invitation = await FamilyInvitationService.send_invitation(
        inviter=guardian, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )

    resolved = await FamilyService.resolve_booking_beneficiary(invitation.invited_user_uuid, guardian)
    assert resolved.uuid == invitation.invited_user_uuid


async def test_resolve_booking_beneficiary_rejects_declined_invitation() -> None:
    from brickworks.auth.models.family_invitation import FamilyInvitationModel, FamilyInvitationStatusEnum
    from brickworks.auth.services.family_invitation_service import FamilyInvitationService

    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    invitation = await FamilyInvitationService.send_invitation(
        inviter=guardian, given_name="Kid", family_name="One", email="kid@example.com", as_dependent=True
    )
    invitation_model = await FamilyInvitationModel.get_by_uuid(invitation.uuid)
    assert invitation_model is not None
    invitation_model.status = FamilyInvitationStatusEnum.DECLINED
    await invitation_model.persist()

    with pytest.raises(NotFoundException):
        await FamilyService.resolve_booking_beneficiary(invitation.invited_user_uuid, guardian)


async def test_resolve_booking_beneficiary_rejects_other_familys_pending_invitee() -> None:
    from brickworks.auth.services.family_invitation_service import FamilyInvitationService

    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    other_guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="Guardian")
    invitation = await FamilyInvitationService.send_invitation(
        inviter=other_guardian, given_name="Kid", family_name="Other", email="other-kid@example.com", as_dependent=True
    )

    with pytest.raises(NotFoundException):
        await FamilyService.resolve_booking_beneficiary(invitation.invited_user_uuid, guardian)


async def test_resolve_booking_beneficiary_rejects_dependent_caller() -> None:
    tenant_uuid = await create_test_tenant()
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Guardian", last_name="One")
    dependent = await create_attached_dependent(guardian)
    stranger = await create_testuser(tenant_uuid=tenant_uuid, first_name="Stranger", last_name="Danger")

    with pytest.raises(ForbiddenException):
        await FamilyService.resolve_booking_beneficiary(stranger.uuid, dependent)


async def test_family_endpoints_404_when_toggle_disabled(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    headers = _headers(await get_auth_headers(user))

    response = await client.get("/common/family/members", headers=headers)
    assert response.status_code == 404


async def test_create_family_and_list_members_via_api(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    guardian = await create_testuser(tenant_uuid=tenant_uuid, first_name="Jane", last_name="Doe")
    headers = _headers(await get_auth_headers(guardian))

    response = await client.post("/common/family/", headers=headers)
    assert response.status_code == 200

    dependent = await create_attached_dependent(guardian, first_name="Kid", last_name="Doe")

    response = await client.get("/common/family/members", headers=headers)
    assert response.status_code == 200
    members = response.json()
    assert {m["uuid"] for m in members} == {guardian.uuid, dependent.uuid}
    guardian_entry = next(m for m in members if m["uuid"] == guardian.uuid)
    assert guardian_entry["is_dependent"] is False
    dependent_entry = next(m for m in members if m["uuid"] == dependent.uuid)
    assert dependent_entry["is_dependent"] is True
    assert dependent_entry["email"] == dependent.email


async def test_dependent_cannot_manage_family_via_api(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    dependent = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=dependent.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_DEPENDENT.name)
    headers = _headers(await get_auth_headers(dependent))

    response = await client.post("/common/family/", headers=headers)
    assert response.status_code == 403

    response = await client.delete("/common/family/dependents/anything", headers=headers)
    assert response.status_code == 403


async def test_remove_dependent_via_api(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _enable_family_accounts(tenant_uuid)
    guardian = await create_testuser(tenant_uuid=tenant_uuid)
    headers = _headers(await get_auth_headers(guardian))
    dependent = await create_attached_dependent(guardian)

    response = await client.delete(f"/common/family/dependents/{dependent.uuid}", headers=headers)
    assert response.status_code == 200

    response = await client.get("/common/family/members", headers=headers)
    assert [m["uuid"] for m in response.json()] == [guardian.uuid]
