from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, exists, select

from brickworks.common.dependencies.user import get_current_user
from brickworks.common.exceptions import ForbiddenException
from brickworks.common.models.user_model import UserFlattenedRoleModel, UserModel
from brickworks.common.role_registry import role_registry
from brickworks.common.roles import ROLE_SUPERADMIN, ROLE_USER_MANAGER, ROLE_USER_UPDATE, ROLE_USER_VIEW
from brickworks.common.schemas.user_schemas import (
    AssignRoleRequest,
    CreateUserRequest,
    UpdateUserRequest,
    UserBaseSchema,
    UserListResponse,
    UserWithRolesSchema,
)
from brickworks.common.services.role_service import RoleService
from brickworks.core.exceptions import DuplicateException, NotFoundException
from brickworks.utils.sqlalchemy import parse_order_by_string
from brickworks.utils.timeutils import now_utc

user_router = r = APIRouter()


async def _user_with_roles_schema(user_model: UserModel) -> UserWithRolesSchema:
    effective_roles = await user_model.get_effective_roles()
    assigned_roles = await user_model.get_assigned_roles()
    response = UserWithRolesSchema.model_validate(user_model)
    response.effective_roles = list(effective_roles)
    response.assigned_roles = list(assigned_roles)
    return response


@r.get("/")
async def get_users(
    page: int = Query(default=0),
    page_size: int = Query(default=10),
    order_by: str | None = None,
    global_filter: str | None = Query(default=None),
    role: str | None = Query(default=None),
    user: UserModel = Depends(get_current_user),
) -> UserListResponse:
    """
    Endpoint to get a list of users in the current tenant.
    """
    if not await user.has_role(ROLE_USER_VIEW.name):
        raise ForbiddenException("User does not have permission to view users.")

    if global_filter:
        where_clause = (UserModel.given_name.ilike(f"%{global_filter}%")) | (
            UserModel.family_name.ilike(f"%{global_filter}%") | UserModel.email.ilike(f"%{global_filter}%")
        )
    else:
        where_clause = None

    if role:
        # filter by effective (flattened) role, matching has_role()/get_effective_roles() semantics
        has_role_clause = exists(
            select(1)
            .select_from(UserFlattenedRoleModel)
            .where(
                (UserFlattenedRoleModel.user_uuid == UserModel.uuid)
                & (UserFlattenedRoleModel.role_name == role)
                & (UserFlattenedRoleModel.tenant_uuid == user.tenant_uuid)
            )
        )
        where_clause = and_(where_clause, has_role_clause) if where_clause is not None else has_role_clause

    order_by_clauses = parse_order_by_string(order_by, UserModel) if order_by else UserModel.given_name.asc()

    users, total = await UserModel.get_paginated_list(
        page=page,
        page_size=page_size,
        tenant_uuid=user.tenant_uuid,
        where=where_clause,
        order_by=order_by_clauses,
    )
    return UserListResponse(
        items=[UserBaseSchema.model_validate(u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@r.get("/by-uuid/{user_uuid}")
async def get_user_by_uuid(
    user_uuid: str,
    user: UserModel = Depends(get_current_user),
) -> UserWithRolesSchema:
    """
    Endpoint to get a user by UUID.
    Requires ROLE_USER_VIEWER role to view users other than oneself.
    """
    if user_uuid == "me":
        user_uuid = user.uuid

    if user_uuid != user.uuid and not await user.has_role(ROLE_USER_VIEW.name):
        raise ForbiddenException("User does not have permission to view other users.")

    user_model = await UserModel.get_one_or_none(
        where=(UserModel.uuid == user_uuid),
        tenant_uuid=user.tenant_uuid,
    )
    if user_model is None:
        raise NotFoundException("User not found.")
    return await _user_with_roles_schema(user_model)


@r.patch("/by-uuid/{user_uuid}")
async def update_user_by_uuid(
    user_uuid: str,
    update_data: UpdateUserRequest,
    user: UserModel = Depends(get_current_user),
) -> UserWithRolesSchema:
    """
    Endpoint to update a user by UUID.
    Requires ROLE_USER_VIEWER role to update users other than oneself.
    """
    if user_uuid == "me":
        user_uuid = user.uuid

    if user_uuid != user.uuid and not await user.has_role(ROLE_USER_UPDATE.name):
        raise ForbiddenException("User does not have permission to update other users.")

    user_model = await UserModel.get_one_or_none(
        where=(UserModel.uuid == user_uuid),
        tenant_uuid=user.tenant_uuid,
    )
    if user_model is None:
        raise NotFoundException("User not found.")

    # Update user fields
    if update_data.given_name is not None:
        user_model.given_name = update_data.given_name
    if update_data.family_name is not None:
        user_model.family_name = update_data.family_name
    if update_data.locale is not None:
        user_model.locale = update_data.locale
    if update_data.timezone_str is not None:
        user_model.timezone_str = update_data.timezone_str
        user_model.timezone_str_updated_at = now_utc()

    await user_model.persist()

    return await _user_with_roles_schema(user_model)


@r.post("/")
async def create_user(
    request: CreateUserRequest,
    user: UserModel = Depends(get_current_user),
) -> UserWithRolesSchema:
    """
    Create a user in the current tenant (e.g. when self-registration is off). Requires ROLE_USER_MANAGER.
    The account has no password; the person logs in via magic link or OIDC with this email.
    """
    if not await user.has_role(ROLE_USER_MANAGER.name):
        raise ForbiddenException("User does not have permission to create users.")
    email = str(request.email)
    if await UserModel.get_one_or_none(where=(UserModel.email == email), tenant_uuid=user.tenant_uuid):
        raise DuplicateException("A user with this email already exists.")
    new_user = await UserModel.create(
        given_name=request.given_name,
        family_name=request.family_name,
        email=email,
        locale=request.locale or user.locale,
        tenant_uuid=user.tenant_uuid,
        password=None,
        email_verified=False,
    )
    return await _user_with_roles_schema(new_user)


@r.post("/by-uuid/{user_uuid}/roles")
async def assign_role(
    user_uuid: str,
    request: AssignRoleRequest,
    user: UserModel = Depends(get_current_user),
) -> UserWithRolesSchema:
    """
    Endpoint to assign a role to a user.
    Requires ROLE_USER_MANAGER. Granting superadmin requires the caller to already be a superadmin.
    """
    if not await user.has_role(ROLE_USER_MANAGER.name):
        raise ForbiddenException("User does not have permission to manage user roles.")
    if request.role_name == ROLE_SUPERADMIN.name and not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("Only a superadmin can grant the superadmin role.")
    role = role_registry.get_role(request.role_name)
    if not role:
        raise NotFoundException(f"Role '{request.role_name}' not found.")
    if not role.visible_in_ui:
        # Roles like `dependent`/`guardian` are only ever assigned as a side effect of
        # FamilyService (which also sets family_uuid) - granting them through the generic
        # role endpoint would leave that invariant broken.
        raise ForbiddenException(f"Role '{request.role_name}' cannot be assigned directly.")

    user_model = await UserModel.get_one_or_none(
        where=(UserModel.uuid == user_uuid),
        tenant_uuid=user.tenant_uuid,
    )
    if user_model is None:
        raise NotFoundException("User not found.")

    await RoleService.assign_role(user_uuid=user_model.uuid, tenant_uuid=user.tenant_uuid, role_name=request.role_name)
    return await _user_with_roles_schema(user_model)


@r.delete("/by-uuid/{user_uuid}/roles/{role_name}")
async def remove_role(
    user_uuid: str,
    role_name: str,
    user: UserModel = Depends(get_current_user),
) -> UserWithRolesSchema:
    """
    Endpoint to remove a role from a user.
    Requires ROLE_USER_MANAGER. Removing superadmin requires the caller to already be a superadmin.
    """
    if not await user.has_role(ROLE_USER_MANAGER.name):
        raise ForbiddenException("User does not have permission to manage user roles.")
    if role_name == ROLE_SUPERADMIN.name and not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("Only a superadmin can remove the superadmin role.")
    role = role_registry.get_role(role_name)
    if not role:
        raise NotFoundException(f"Role '{role_name}' not found.")
    if not role.visible_in_ui:
        raise ForbiddenException(f"Role '{role_name}' cannot be removed directly.")

    user_model = await UserModel.get_one_or_none(
        where=(UserModel.uuid == user_uuid),
        tenant_uuid=user.tenant_uuid,
    )
    if user_model is None:
        raise NotFoundException("User not found.")

    await RoleService.remove_role(user_uuid=user_model.uuid, tenant_uuid=user.tenant_uuid, role_name=role_name)
    return await _user_with_roles_schema(user_model)
