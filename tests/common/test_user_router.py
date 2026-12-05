from httpx import AsyncClient

from brickworks.common.roles import ROLE_ADMIN, ROLE_DEPENDENT, ROLE_SUPERADMIN, ROLE_USER_VIEW
from brickworks.common.schemas.user_schemas import UserListResponse, UserWithRolesSchema
from brickworks.common.services.role_service import RoleService
from tests.common.util import create_test_tenant, create_testuser, get_auth_headers


async def test_list_users(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)

    # Create additional users
    for counter in range(5):
        await create_testuser(tenant_uuid=tenant_uuid, first_name="Another", last_name=f"User {counter}")

    # Test with sufficient permissions
    response = await client.get("/common/users/", headers=auth_headers)
    assert response.status_code == 403

    # Assign viewer role to the user
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_USER_VIEW.name)

    response = await client.get("/common/users/?page_size=5", headers=auth_headers)
    assert response.status_code == 200

    data = UserListResponse.model_validate(response.json())
    assert data.total == 6
    assert len(data.items) == 5


async def test_list_users_filtered_by_role(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_USER_VIEW.name)

    superadmin_user = await create_testuser(tenant_uuid=tenant_uuid, first_name="Super", last_name="Admin")
    await RoleService.assign_role(
        user_uuid=superadmin_user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_SUPERADMIN.name
    )

    other_user = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="User")

    # filter by a directly-assigned role
    response = await client.get(f"/common/users/?role={ROLE_SUPERADMIN.name}", headers=auth_headers)
    assert response.status_code == 200
    data = UserListResponse.model_validate(response.json())
    assert data.total == 1
    assert data.items[0].uuid == superadmin_user.uuid

    # filter by an effective (inherited, not directly-assigned) role - superadmin inherits
    # user_view, so it should match too, alongside the user it was directly assigned to
    response = await client.get(f"/common/users/?role={ROLE_USER_VIEW.name}", headers=auth_headers)
    assert response.status_code == 200
    data = UserListResponse.model_validate(response.json())
    returned_uuids = {item.uuid for item in data.items}
    assert user.uuid in returned_uuids
    assert superadmin_user.uuid in returned_uuids
    assert other_user.uuid not in returned_uuids


async def test_get_user_by_uuid(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)

    # Create another user
    other_user = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="User")

    # Test getting own user info
    response = await client.get(f"/common/users/by-uuid/{user.uuid}", headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert data.uuid == user.uuid

    # Test getting another user's info without permission
    response = await client.get(f"/common/users/by-uuid/{other_user.uuid}", headers=auth_headers)
    assert response.status_code == 403

    # Assign viewer role to the user
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_SUPERADMIN.name)

    # Test getting another user's info with permission
    response = await client.get(f"/common/users/by-uuid/{other_user.uuid}", headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert data.uuid == other_user.uuid

    # Test getting 'me' alias -> should show own info and roles
    response = await client.get("/common/users/by-uuid/me", headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert data.uuid == user.uuid
    assert ROLE_SUPERADMIN.name in data.effective_roles
    assert ROLE_SUPERADMIN.name in data.assigned_roles
    assert ROLE_USER_VIEW.name not in data.assigned_roles  # we only assigned SUPERADMIN role
    assert ROLE_USER_VIEW.name in data.effective_roles  # but USER_VIEWER is inherited


async def test_update_user_by_uuid(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)

    # Test updating own user info
    update_payload = {
        "given_name": "Updated",
        "family_name": "User",
        "locale": "en",
    }
    response = await client.patch(f"/common/users/by-uuid/{user.uuid}", json=update_payload, headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert data.given_name == "Updated"
    assert data.family_name == "User"
    assert data.locale == "en"

    # Create another user
    other_user = await create_testuser(tenant_uuid=tenant_uuid, first_name="Other", last_name="User")

    # Test updating another user's info without permission
    response = await client.patch(f"/common/users/by-uuid/{other_user.uuid}", json=update_payload, headers=auth_headers)
    assert response.status_code == 403

    # Assign superadmin role to the user
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_SUPERADMIN.name)

    # Test updating another user's info with permission
    response = await client.patch(f"/common/users/by-uuid/{other_user.uuid}", json=update_payload, headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert data.given_name == "Updated"
    assert data.family_name == "User"
    assert data.locale == "en"


async def test_assign_role_requires_permission(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles", json={"role_name": "user_manager"}, headers=auth_headers
    )
    assert response.status_code == 403


async def test_assign_role_success(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles", json={"role_name": "user_manager"}, headers=auth_headers
    )
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert "user_manager" in data.assigned_roles
    # user_manager inherits user_update, so the fixed inheritance shows up in effective_roles too
    assert "user_update" in data.effective_roles


async def test_assign_role_unknown_role_returns_404(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles", json={"role_name": "does-not-exist"}, headers=auth_headers
    )
    assert response.status_code == 404


async def test_assign_role_is_idempotent(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    for _ in range(2):
        response = await client.post(
            f"/common/users/by-uuid/{target.uuid}/roles", json={"role_name": "user_manager"}, headers=auth_headers
        )
        assert response.status_code == 200


async def test_assign_superadmin_role_requires_superadmin(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    # ROLE_ADMIN grants ROLE_USER_MANAGER, but not ROLE_SUPERADMIN
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles",
        json={"role_name": ROLE_SUPERADMIN.name},
        headers=auth_headers,
    )
    assert response.status_code == 403


async def test_assign_superadmin_role_allowed_for_superadmin(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_SUPERADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles",
        json={"role_name": ROLE_SUPERADMIN.name},
        headers=auth_headers,
    )
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert ROLE_SUPERADMIN.name in data.assigned_roles


async def test_remove_role_requires_permission(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")
    await RoleService.assign_role(user_uuid=target.uuid, tenant_uuid=tenant_uuid, role_name="user_manager")

    response = await client.delete(f"/common/users/by-uuid/{target.uuid}/roles/user_manager", headers=auth_headers)
    assert response.status_code == 403


async def test_remove_role_success(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")
    await RoleService.assign_role(user_uuid=target.uuid, tenant_uuid=tenant_uuid, role_name="user_manager")

    response = await client.delete(f"/common/users/by-uuid/{target.uuid}/roles/user_manager", headers=auth_headers)
    assert response.status_code == 200
    data = UserWithRolesSchema.model_validate(response.json())
    assert "user_manager" not in data.assigned_roles
    assert "user_update" not in data.effective_roles


async def test_remove_superadmin_role_requires_superadmin(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")
    await RoleService.assign_role(user_uuid=target.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_SUPERADMIN.name)

    response = await client.delete(
        f"/common/users/by-uuid/{target.uuid}/roles/{ROLE_SUPERADMIN.name}", headers=auth_headers
    )
    assert response.status_code == 403


async def test_assign_role_rejects_family_managed_role(client: AsyncClient) -> None:
    """
    ROLE_DEPENDENT/ROLE_GUARDIAN are only ever meant to be assigned via FamilyService,
    which also keeps family_uuid in sync - granting them through the generic role
    endpoint would leave that invariant broken.
    """
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")

    response = await client.post(
        f"/common/users/by-uuid/{target.uuid}/roles", json={"role_name": ROLE_DEPENDENT.name}, headers=auth_headers
    )
    assert response.status_code == 403


async def test_remove_role_rejects_family_managed_role(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    auth_headers = await get_auth_headers(user)
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    target = await create_testuser(tenant_uuid=tenant_uuid, first_name="Target", last_name="User")
    await RoleService.assign_role(user_uuid=target.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_DEPENDENT.name)

    response = await client.delete(
        f"/common/users/by-uuid/{target.uuid}/roles/{ROLE_DEPENDENT.name}", headers=auth_headers
    )
    assert response.status_code == 403


async def test_create_user_requires_user_manager(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    payload = {"given_name": "Sonja", "family_name": "Example", "email": "sonja@example.com"}

    response = await client.post("/common/users/", json=payload, headers=await get_auth_headers(user))

    assert response.status_code == 403


async def test_admin_creates_user(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    admin = await create_testuser(tenant_uuid=tenant_uuid)
    await RoleService.assign_role(user_uuid=admin.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_ADMIN.name)
    headers = await get_auth_headers(admin)
    payload = {"given_name": "Sonja", "family_name": "Example", "email": "sonja@example.com"}

    response = await client.post("/common/users/", json=payload, headers=headers)

    assert response.status_code == 200
    created = UserWithRolesSchema.model_validate(response.json())
    assert created.email == "sonja@example.com"
    assert created.tenant_uuid == tenant_uuid
    assert created.assigned_roles == []

    # the same email can't be created twice
    response = await client.post("/common/users/", json=payload, headers=headers)
    assert response.status_code == 409
