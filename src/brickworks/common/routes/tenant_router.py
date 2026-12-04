from fastapi import APIRouter, Depends

from brickworks.common.dependencies.user import (
    UserModel,
    get_current_user,
)
from brickworks.common.exceptions import ForbiddenException, InvalidDomainException
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.roles import ROLE_SUPERADMIN
from brickworks.common.schemas.tenant_schemas import (
    CreateTenantRequest,
    TenantBaseSchema,
    TenantListResponse,
    UpdateTenantRequest,
)
from brickworks.core.exceptions import DuplicateException, NotFoundException
from brickworks.utils.sqlalchemy import parse_order_by_string

tenant_router = r = APIRouter()


@r.get("/")
async def get_tenants(
    page: int = 0,
    page_size: int = 10,
    order_by: str | None = None,
    global_filter: str | None = None,
    user: UserModel = Depends(get_current_user),
) -> TenantListResponse:
    if not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to view tenants.")

    # Parse and validate the order_by parameter
    order_by_clauses = parse_order_by_string(order_by, TenantModel) if order_by else TenantModel.name.asc()
    if global_filter:
        # Apply a simple global filter on the name and domain fields
        where_clause = (TenantModel.name.ilike(f"%{global_filter}%")) | (TenantModel.domain.ilike(f"%{global_filter}%"))
    else:
        where_clause = None
    tenants, total = await TenantModel.get_paginated_list(
        page=page,
        page_size=page_size,
        order_by=order_by_clauses,
        where=where_clause,
    )

    return TenantListResponse(
        items=[TenantBaseSchema.model_validate(tenant) for tenant in tenants],
        total=total,
        page=page,
        page_size=page_size,
    )


@r.get("/{tenant_uuid}")
async def get_tenant(
    tenant_uuid: str,
    user: UserModel = Depends(get_current_user),
) -> TenantBaseSchema:
    if not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to view tenants.")
    tenant = await TenantModel.get_one_or_none(where=(TenantModel.uuid == tenant_uuid))
    if not tenant:
        raise NotFoundException("Tenant not found.")
    return TenantBaseSchema.model_validate(tenant)


@r.post("/")
async def create_tenant(
    request: CreateTenantRequest,
    user: UserModel = Depends(get_current_user),
) -> TenantBaseSchema:
    if not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to create tenants.")
    tenant = await TenantModel.create(
        name=request.name,
        domain=request.domain,
        description=request.description,
        active=request.active,
    )
    return TenantBaseSchema.model_validate(tenant)


@r.put("/{tenant_uuid}")
async def update_tenant(
    tenant_uuid: str,
    request: UpdateTenantRequest,
    user: UserModel = Depends(get_current_user),
) -> TenantBaseSchema:
    if not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to update tenants.")
    tenant = await TenantModel.get_one_or_none(where=(TenantModel.uuid == tenant_uuid))
    if not tenant:
        raise NotFoundException("Tenant not found.")
    if request.name is not None:
        if not await TenantModel.is_unique(name=request.name, domain=tenant.domain, self_uuid=tenant.uuid):
            raise DuplicateException("Tenant with the same name or domain already exists.")
        tenant.name = request.name
    if request.domain is not None:
        if not TenantModel.validate_domain(request.domain):
            raise InvalidDomainException(f"Invalid domain format: {request.domain}")
        if not await TenantModel.is_unique(domain=request.domain, name=tenant.name, self_uuid=tenant.uuid):
            raise DuplicateException("Tenant with the same name or domain already exists.")
        tenant.domain = request.domain
    if request.description is not None:
        tenant.description = request.description
    if request.active is not None:
        tenant.active = request.active
    await tenant.persist()
    return TenantBaseSchema.model_validate(tenant)


@r.delete("/{tenant_uuid}")
async def delete_tenant(
    tenant_uuid: str,
    user: UserModel = Depends(get_current_user),
) -> None:
    if not await user.has_role(ROLE_SUPERADMIN.name):
        raise ForbiddenException("User does not have permission to delete tenants.")
    tenant = await TenantModel.get_one_or_none(where=(TenantModel.uuid == tenant_uuid))
    if not tenant:
        raise NotFoundException("Tenant not found.")
    await tenant.delete()
