from fastapi import APIRouter, Depends

from brickworks.common.dependencies.user import (
    TenantModel,
    UserModel,
    get_current_user,
    get_current_user_optional,
    get_tenant,
)
from brickworks.common.exceptions import ForbiddenException
from brickworks.common.roles import ROLE_SUPERADMIN
from brickworks.common.schemas.configuration_schema import (
    ConfigurationBatchUpdateRequest,
    ConfigurationSchema,
    ConfigurationSchemaListResponse,
    ConfigurationUpdateRequest,
)
from brickworks.common.services.configuration_service import ConfigurationService

configuration_router = r = APIRouter()


@r.get("/")
async def get_configurations(
    user: UserModel | None = Depends(get_current_user_optional),
    tenant: TenantModel = Depends(get_tenant),
    tenant_uuid: str | None = None,
) -> ConfigurationSchemaListResponse:
    tenant_uuid = tenant_uuid or tenant.uuid
    # only superusers can access configurations of other tenants
    if tenant_uuid != tenant.uuid and (not user or not await user.has_role(ROLE_SUPERADMIN.name)):
        raise ForbiddenException("User does not have permission to view tenant configurations.")
    return ConfigurationSchemaListResponse(
        configurations=await ConfigurationService.get_configurations_by_user(user=user, tenant_uuid=tenant_uuid)
    )


@r.post("/")
async def batch_update_configurations(
    request: ConfigurationBatchUpdateRequest,
    user: UserModel = Depends(get_current_user),
    tenant_uuid: str | None = None,
) -> ConfigurationSchemaListResponse:
    tenant_uuid = tenant_uuid or user.tenant_uuid
    # only superusers can modify configurations of other tenants
    if tenant_uuid != user.tenant_uuid and not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to modify tenant configurations.")

    for key, value in request.configurations.items():
        if not await ConfigurationService.can_user_modify_configuration(user=user, key=key):
            raise ForbiddenException(f"User does not have permission to modify configuration '{key}'.")
        await ConfigurationService.set_configuration(tenant_uuid=tenant_uuid, key=key, value=value)

    return ConfigurationSchemaListResponse(
        configurations=await ConfigurationService.get_configurations_by_user(user=user, tenant_uuid=tenant_uuid)
    )


@r.post("/{key}")
async def update_configuration(
    request: ConfigurationUpdateRequest,
    key: str,
    user: UserModel = Depends(get_current_user),
    tenant_uuid: str | None = None,
) -> ConfigurationSchema:
    tenant_uuid = tenant_uuid or user.tenant_uuid
    # only superusers can modify configurations of other tenants
    if tenant_uuid != user.tenant_uuid and not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to modify tenant configurations.")

    if not await ConfigurationService.can_user_modify_configuration(user=user, key=key):
        raise ForbiddenException("User does not have permission to modify this configuration.")

    await ConfigurationService.set_configuration(tenant_uuid=tenant_uuid, key=key, value=request.value)
    return await ConfigurationService.get_configuration(tenant_uuid=tenant_uuid, key=key)
