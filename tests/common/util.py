from brickworks.auth.schemas.auth_schemas import TokenSchema
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel


async def create_test_tenant(name: str = "unittest", domain: str = "example.com") -> str:
    tenant = await TenantModel.create(name=name, domain=domain)
    return tenant.uuid


async def create_testuser(
    tenant_uuid: str,
    first_name: str = "Test",
    last_name: str = "User",
) -> UserModel:
    user = await UserModel.create(
        given_name=first_name,
        family_name=last_name,
        email=f"{first_name.lower()}.{last_name.lower()}@example.com",
        password="password",
        tenant_uuid=tenant_uuid,
        email_verified=True,
    )
    return user


async def create_attached_dependent(guardian: UserModel, first_name: str = "Kid", last_name: str = "One") -> UserModel:
    """
    Creates a dependent already attached to guardian's family - mirrors what
    accept_invitation actually does, bypassing the invitation round trip for test setup.
    """
    from brickworks.common.services.family_service import FamilyService

    dependent = await create_testuser(guardian.tenant_uuid, first_name, last_name)
    family = await FamilyService.get_or_create_family(guardian)
    await FamilyService.attach_member(family, dependent, as_dependent=True)
    return dependent


async def get_session_token(user: UserModel) -> TokenSchema:
    session = await AuthSessionModel.create(user_uuid=user.uuid, tenant_uuid=user.tenant_uuid)
    token = await session.get_token()
    return token


async def get_auth_headers(user: UserModel) -> dict[str, str]:
    token = await get_session_token(user)
    return {"Authorization": f"Bearer {token.access_token}"}
