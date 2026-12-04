from unittest import mock

import pytest

from brickworks.common.dependencies.user import (
    user_with_any_role,
    user_with_role,
    user_with_roles,
)
from brickworks.common.exceptions import ForbiddenException
from brickworks.common.models import TenantModel, UserModel
from brickworks.common.role_registry import Role, RoleRegistry
from brickworks.common.services.role_service import RoleService

test_role_registry = RoleRegistry()

ROLE_VIEWER = Role(name="viewer", description="Viewer")
ROLE_EDITOR = Role(name="editor", description="Editor", inherits_roles=[ROLE_VIEWER])
ROLE_ADMIN = Role(name="admin", description="Admin", inherits_roles=[ROLE_EDITOR])
ROLE_MODERATOR = Role(name="moderator", description="Moderator")
ROLE_DEVELOPER = Role(name="developer", description="Developer")
# UserModel.create() fires the USER_CREATED signal, which (once app.academy is loaded, as it
# is anywhere in a full test run) assigns "student" via RoleService.assign_role() - it needs to
# exist in this isolated registry too, or that assignment raises.
ROLE_STUDENT = Role(name="student", description="Student")

test_role_registry.register_role(ROLE_VIEWER)
test_role_registry.register_role(ROLE_EDITOR)
test_role_registry.register_role(ROLE_ADMIN)
test_role_registry.register_role(ROLE_MODERATOR)
test_role_registry.register_role(ROLE_DEVELOPER)
test_role_registry.register_role(ROLE_STUDENT)


async def create_test_user(role_names: list[str] | None = None) -> UserModel:
    tenant = await TenantModel.create(name="unittest", domain="example.com")
    user = await UserModel.create(
        given_name="Test", family_name="User", email="test@example.com", tenant_uuid=tenant.uuid
    )
    if role_names:
        for role_name in role_names:
            await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=user.tenant_uuid, role_name=role_name)
    return user


class TestUserWithRole:
    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_role_success(self) -> None:
        user = await create_test_user(["admin"])

        # Get the dependency function
        check_role = user_with_role("admin")

        # Call it with the user
        result = await check_role(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_role_inherited_success(self) -> None:
        # User with "admin" role should also have "viewer" and "editor" roles
        user = await create_test_user(["admin"])

        check_viewer = user_with_role("viewer")
        result = await check_viewer(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_role_forbidden(self) -> None:
        user = await create_test_user(["viewer"])

        check_admin = user_with_role("admin")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_admin(user)

        assert "Role 'admin' is required" in str(exc_info.value.detail)

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_role_no_roles(self) -> None:
        user = await create_test_user()

        check_viewer = user_with_role("viewer")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_viewer(user)

        assert "Role 'viewer' is required" in str(exc_info.value.detail)


class TestUserWithAnyRole:
    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_any_role_first_match(self) -> None:
        user = await create_test_user(["admin"])

        check_any = user_with_any_role("admin", "moderator")
        result = await check_any(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_any_role_second_match(self) -> None:
        user = await create_test_user(["moderator"])

        check_any = user_with_any_role("admin", "moderator")
        result = await check_any(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_any_role_inherited_match(self) -> None:
        # User with "admin" inherits "viewer" and "editor"
        user = await create_test_user(["admin"])

        check_any = user_with_any_role("viewer", "moderator")
        result = await check_any(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_any_role_no_match(self) -> None:
        user = await create_test_user(["viewer"])

        check_any = user_with_any_role("admin", "moderator")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_any(user)

        assert "One of the following roles is required: admin, moderator" in str(exc_info.value.detail)

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_any_role_no_roles(self) -> None:
        user = await create_test_user()

        check_any = user_with_any_role("admin", "moderator", "developer")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_any(user)

        assert "admin, moderator, developer" in str(exc_info.value.detail)


class TestUserWithRoles:
    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_roles_all_match(self) -> None:
        user = await create_test_user(["admin", "developer"])

        check_all = user_with_roles("admin", "developer")
        result = await check_all(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_roles_inherited_match(self) -> None:
        # User with "admin" inherits "viewer" and "editor"
        user = await create_test_user(["admin"])

        check_all = user_with_roles("viewer", "editor", "admin")
        result = await check_all(user)
        assert result == user

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_roles_partial_match(self) -> None:
        user = await create_test_user(["admin"])

        check_all = user_with_roles("admin", "moderator")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_all(user)

        assert "Role 'moderator' is required" in str(exc_info.value.detail)

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_roles_no_match(self) -> None:
        user = await create_test_user(["viewer"])

        check_all = user_with_roles("admin", "moderator")

        with pytest.raises(ForbiddenException) as exc_info:
            await check_all(user)

        assert "Role 'admin' is required" in str(exc_info.value.detail)

    @mock.patch("brickworks.common.services.role_service.role_registry", test_role_registry)
    async def test_user_with_roles_single_role(self) -> None:
        # Should work with just one role too
        user = await create_test_user(["viewer"])

        check_all = user_with_roles("viewer")
        result = await check_all(user)
        assert result == user
