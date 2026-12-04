from fastapi import APIRouter, Depends

from brickworks.common.dependencies.user import require_family_accounts_enabled, require_guardian
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_DEPENDENT
from brickworks.common.schemas.family_schemas import FamilyMemberSchema
from brickworks.common.services.family_service import FamilyService

family_router = r = APIRouter(
    dependencies=[Depends(require_family_accounts_enabled)],
)


async def _family_member_schema(user: UserModel) -> FamilyMemberSchema:
    return FamilyMemberSchema(
        uuid=user.uuid,
        given_name=user.given_name,
        family_name=user.family_name,
        email=user.email,
        is_dependent=await user.has_role(ROLE_DEPENDENT.name),
    )


@r.post("/")
async def create_family(user: UserModel = Depends(require_guardian)) -> FamilyMemberSchema:
    """
    Creates (or returns, if it already exists) the caller's own family with no other
    members yet - the explicit "Create Family" action, distinct from the implicit
    auto-create that also happens the first time someone is added or invited.
    """
    await FamilyService.get_or_create_family(user)
    return await _family_member_schema(user)


@r.get("/members")
async def list_members(user: UserModel = Depends(require_guardian)) -> list[FamilyMemberSchema]:
    members = await FamilyService.list_family_members(user)
    return [await _family_member_schema(member) for member in members]


@r.delete("/dependents/{dependent_uuid}")
async def remove_dependent(dependent_uuid: str, user: UserModel = Depends(require_guardian)) -> None:
    await FamilyService.remove_dependent(guardian=user, dependent_uuid=dependent_uuid)
