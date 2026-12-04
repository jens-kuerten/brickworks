from unittest import mock

from brickworks.common.models import TenantModel, UserModel
from brickworks.common.role_registry import Role, RoleRegistry
from brickworks.common.services.role_service import RoleService

test_role_registry = RoleRegistry()

ROLE_A = Role(name="role_a", description="Role A")
ROLE_B = Role(name="role_b", description="Role B", inherits_roles=[ROLE_A])
ROLE_C = Role(name="role_c", description="Role C", inherits_roles=[ROLE_B])
# UserModel.create() fires the USER_CREATED signal, which (once app.academy is loaded, as it
# is anywhere in a full test run) assigns "student" via RoleService.assign_role() - it needs to
# exist in every isolated registry used below, or that assignment raises.
ROLE_STUDENT = Role(name="student", description="Student")

test_role_registry.register_role(ROLE_A)
test_role_registry.register_role(ROLE_B)
test_role_registry.register_role(ROLE_C)
test_role_registry.register_role(ROLE_STUDENT)


async def create_test_data() -> tuple[TenantModel, UserModel, UserModel, UserModel]:
    tenant = await TenantModel.create(name="unittest", domain="example.com")
    user1 = await UserModel.create(
        given_name="Test1", family_name="User", email="test1@example.com", tenant_uuid=tenant.uuid
    )
    user2 = await UserModel.create(
        given_name="Test2", family_name="User", email="test2@example.com", tenant_uuid=tenant.uuid
    )
    user3 = await UserModel.create(
        given_name="Test3", family_name="User", email="test3@example.com", tenant_uuid=tenant.uuid
    )
    return tenant, user1, user2, user3


class TestUserRoles:
    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_assign_and_remove_roles(self) -> None:
        _, user1, user2, user3 = await create_test_data()

        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_a")
        await RoleService.assign_role(user_uuid=user2.uuid, tenant_uuid=user2.tenant_uuid, role_name="role_b")
        await RoleService.assign_role(user_uuid=user3.uuid, tenant_uuid=user3.tenant_uuid, role_name="role_c")

        roles_user1 = await user1.get_effective_roles()
        roles_user2 = await user2.get_effective_roles()
        roles_user3 = await user3.get_effective_roles()

        # every user also gets "student" automatically (app.academy's USER_CREATED handler)
        assert set(roles_user1) == {"role_a", "student"}
        assert set(roles_user2) == {"role_a", "role_b", "student"}
        assert set(roles_user3) == {"role_a", "role_b", "role_c", "student"}

        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_b")
        roles_user1_updated = await user1.get_effective_roles()
        assert set(roles_user1_updated) == {"role_a", "role_b", "student"}

        await RoleService.remove_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_b")
        roles_user1_after_removal = await user1.get_effective_roles()
        assert set(roles_user1_after_removal) == {"role_a", "student"}

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_has_role(self) -> None:
        _, user1, user2, _ = await create_test_data()

        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_b")
        await RoleService.assign_role(user_uuid=user2.uuid, tenant_uuid=user2.tenant_uuid, role_name="role_a")

        assert await user1.has_role("role_a") is True
        assert await user1.has_role("role_b") is True
        assert await user1.has_role("role_c") is False

        assert await user2.has_role("role_a") is True
        assert await user2.has_role("role_b") is False
        assert await user2.has_role("role_c") is False

        assert await user1.has_role("non_existent_role") is False

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_assigning_existing_role_does_not_duplicate(self) -> None:
        _, user1, _, _ = await create_test_data()

        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_a")
        # Assigning the same role again
        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_a")

        roles_user1 = await user1.get_effective_roles()
        assert set(roles_user1) == {"role_a", "student"}  # Should not duplicate roles

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_removing_nonexistent_role_noop(self) -> None:
        _, user1, _, _ = await create_test_data()

        await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_a")
        # Removing a role that wasn't assigned
        await RoleService.remove_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_b")

        roles_user1 = await user1.get_effective_roles()
        assert set(roles_user1) == {"role_a", "student"}  # Should remain unchanged

    async def test_rebuild_flattened_roles(self) -> None:
        dynamic_registry = RoleRegistry()
        role_x = Role(name="role_x", description="Role X")
        role_y = Role(name="role_y", description="Role Y", inherits_roles=[role_x])

        dynamic_registry.register_role(role_x)
        dynamic_registry.register_role(role_y)
        dynamic_registry.register_role(Role(name="student", description="Student"))

        with mock.patch("brickworks.common.services.role_service.role_registry", dynamic_registry):
            _, user1, _, _ = await create_test_data()

            await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="role_y")

            roles_user1 = await user1.get_effective_roles()
            assert set(roles_user1) == {"role_x", "role_y", "student"}

            # Now, modify the role registry to add a new inheritance
            role_z = Role(name="role_z", description="Role Z")
            role_x.add_inherited_role(role_z)

            assert set(role_y.get_all_inherited_roles()) == {
                "role_x",
                "role_y",
                "role_z",
            }

            # Rebuild flattened roles
            await RoleService.rebuild_all_flattened_roles()

            updated_roles_user1 = await user1.get_effective_roles()
            assert set(updated_roles_user1) == {"role_x", "role_y", "role_z", "student"}

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_assign_invalid_role_raises(self) -> None:
        _, user1, _, _ = await create_test_data()

        try:
            await RoleService.assign_role(
                user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="non_existent_role"
            )
            raise AssertionError("Expected ValueError for invalid role")
        except ValueError as e:
            assert str(e) == "Role 'non_existent_role' does not exist in the registry."

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_recalculate_handles_removed_role_gracefully(self) -> None:
        """Test that rebuild_all_flattened_roles handles roles removed from registry."""
        dynamic_registry = RoleRegistry()
        dynamic_registry.register_role(Role(name="temp_role", description="Temporary Role"))
        dynamic_registry.register_role(Role(name="student", description="Student"))

        with mock.patch("brickworks.common.services.role_service.role_registry", dynamic_registry):
            _, user1, _, _ = await create_test_data()
            await RoleService.assign_role(user_uuid=user1.uuid, tenant_uuid=user1.tenant_uuid, role_name="temp_role")

            roles_before = await user1.get_effective_roles()
            assert set(roles_before) == {"temp_role", "student"}

        # Now registry doesn't have the role - rebuild should handle gracefully
        empty_registry = RoleRegistry()
        with mock.patch("brickworks.common.services.role_service.role_registry", empty_registry):
            # This should not crash even though temp_role doesn't exist
            count = await RoleService.rebuild_all_flattened_roles()
            assert count >= 1  # At least user1 was processed

            roles_after = await user1.get_effective_roles()
            assert set(roles_after) == set()  # No roles since temp_role was removed
