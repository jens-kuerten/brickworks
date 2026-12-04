from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Header, Request
from fastapi.security import OAuth2PasswordBearer

from brickworks.common.constants import JWT_SCOPE
from brickworks.common.exceptions import ForbiddenException, InvalidDomainException, UnauthorizedException
from brickworks.common.jwt import validate_jwt
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_DEPENDENT
from brickworks.common.services.configuration_service import ConfigurationService
from brickworks.core.exceptions import NotFoundException
from brickworks.core.log_context import tenant_uuid_var

oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


async def get_current_session_optional(token: str = Depends(oauth2_scheme_optional)) -> AuthSessionModel | None:
    """
    Returns current session.
    Raises UnauthorizedException if no token is supplied or if the token is invalid.
    """
    if not token:
        return None
    token_data = validate_jwt(token, required_scopes=[JWT_SCOPE])
    tenant_uuid = token_data.get("tenant_uuid")
    session_uuid = token_data.get("session_uuid")
    if not session_uuid or not tenant_uuid:
        return None
    tenant_uuid_var.set(str(tenant_uuid))
    session = await AuthSessionModel.get_one_or_none(
        where=(AuthSessionModel.uuid == str(session_uuid)), tenant_uuid=str(tenant_uuid)
    )
    if not session:
        return None
    return session


async def get_current_session(
    session: AuthSessionModel | None = Depends(get_current_session_optional),
) -> AuthSessionModel:
    """
    Returns current session.
    Raises UnauthorizedException if no token is supplied or if the token is invalid.
    """
    if not session:
        raise UnauthorizedException
    return session


async def get_current_user(session: AuthSessionModel = Depends(get_current_session)) -> UserModel:
    """
    Returns current user.
    Raises UnauthorizedException if no token is supplied or if the token is invalid.
    """
    user = await UserModel.get_by_uuid(session.user_uuid)
    if not user:
        raise UnauthorizedException
    return user


async def get_current_user_optional(
    session: AuthSessionModel | None = Depends(get_current_session_optional),
) -> UserModel | None:
    """
    Returns current user, if a token is supplied, otherwise None.
    """
    if not session:
        return None
    try:
        return await get_current_user(session)
    except UnauthorizedException:
        return None


def user_with_role(role_name: str) -> Callable[..., Any]:
    """
    Dependency factory that requires the current user to have a specific role.
    Raises ForbiddenException if the user doesn't have the role.

    Usage:
        @router.get("/admin")
        async def admin_endpoint(user: UserModel = Depends(require_role("admin"))):
            ...
    """

    async def check_role(user: UserModel = Depends(get_current_user)) -> UserModel:
        if not await user.has_role(role_name):
            raise ForbiddenException(msg=f"Role '{role_name}' is required")
        return user

    return check_role


def user_with_any_role(*role_names: str) -> Callable[..., Any]:
    """
    Dependency factory that requires the current user to have at least one of the specified roles.
    Raises ForbiddenException if the user doesn't have any of the roles.

    Usage:
        @router.get("/moderator")
        async def moderator_endpoint(
            user: UserModel = Depends(require_any_role("admin", "moderator"))
        ):
            ...
    """

    async def check_any_role(user: UserModel = Depends(get_current_user)) -> UserModel:
        for role_name in role_names:
            if await user.has_role(role_name):
                return user
        roles_str = ", ".join(role_names)
        raise ForbiddenException(msg=f"One of the following roles is required: {roles_str}")

    return check_any_role


def user_with_roles(*role_names: str) -> Callable[..., Any]:
    """
    Dependency factory that requires the current user to have all of the specified roles.
    Raises ForbiddenException if the user doesn't have all of the roles.

    Usage:
        @router.get("/special")
        async def special_endpoint(
            user: UserModel = Depends(require_all_roles("admin", "developer"))
        ):
            ...
    """

    async def check_all_roles(user: UserModel = Depends(get_current_user)) -> UserModel:
        for role_name in role_names:
            if not await user.has_role(role_name):
                raise ForbiddenException(msg=f"Role '{role_name}' is required")
        return user

    return check_all_roles


async def require_guardian(user: UserModel = Depends(get_current_user)) -> UserModel:
    """
    Dependency that rejects a session belonging to a dependent (managed/child) account.
    This is the negative check none of the user_with_role* factories above express, and
    the single server-side enforcement point every family/invitation endpoint relies on -
    a dependent session cannot start a family or add/remove members.
    """
    if await user.has_role(ROLE_DEPENDENT.name):
        raise ForbiddenException(msg="Dependent accounts cannot manage family members")
    return user


async def get_origin(
    origin: Annotated[str | None, Header()] = None, referer: Annotated[str | None, Header()] = None
) -> str | None:
    """
    Extracts domain from the Origin header.
    Returns None if no Origin header is supplied.
    """
    if not origin and not referer:
        return None
    # Example origin: "https://tenant1.brickworks.app"
    return origin or referer


async def get_client_ip(request: Request) -> str | None:
    """
    FastAPI dependency to extract the client's IP address.
    Prefers `X-Forwarded-For` (first value), then `X-Real-IP`, then common CDN headers,
    and falls back to `request.client.host`.
    """
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    xr = (
        request.headers.get("x-real-ip")
        or request.headers.get("x-client-ip")
        or request.headers.get("cf-connecting-ip")
        or request.headers.get("true-client-ip")
    )
    if xr:
        return xr
    client = request.client
    return client.host if client else None


async def get_tenant(
    origin_netloc: str | None = Depends(get_origin),
) -> TenantModel:
    """
    Extracts tenant subdomain from the Origin header's netloc.
    Returns None if no Origin header is supplied.
    """
    if not origin_netloc:
        raise UnauthorizedException("Missing Origin or Referer header")

    tenant = await TenantModel.get_by_domain(origin_netloc)
    if not tenant:
        raise InvalidDomainException
    tenant_uuid_var.set(tenant.uuid)
    return tenant


async def require_family_accounts_enabled(tenant: TenantModel = Depends(get_tenant)) -> None:
    """
    Dependency that gates every family/invitation endpoint behind the per-tenant
    'bw_family_accounts_enabled' configuration flag. Raises NotFoundException (not
    ForbiddenException) when disabled, so a tenant that hasn't turned the feature on
    behaves as if these endpoints don't exist at all, rather than revealing they do.
    """
    config = await ConfigurationService.get_configuration(tenant_uuid=tenant.uuid, key="bw_family_accounts_enabled")
    if config.value != "true":
        raise NotFoundException("Family accounts are not enabled for this tenant.")
