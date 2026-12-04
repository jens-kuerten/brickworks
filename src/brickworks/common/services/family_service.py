from collections.abc import Sequence

from brickworks.common.exceptions import ForbiddenException
from brickworks.common.models.family_model import FamilyModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.roles import ROLE_DEPENDENT, ROLE_GUARDIAN
from brickworks.common.services.role_service import RoleService
from brickworks.core.exceptions import NotFoundException


class FamilyService:
    @staticmethod
    async def get_or_create_family(inviter: UserModel) -> FamilyModel:
        """
        Returns the inviter's existing family, or creates one the first time they add or
        invite anyone (or explicitly click "Create Family").
        """
        family = None
        if inviter.family_uuid:
            family = await FamilyModel.get_by_uuid(inviter.family_uuid)

        if not family:
            family = FamilyModel(tenant_uuid=inviter.tenant_uuid)
            await family.persist()
            inviter.family_uuid = family.uuid
            await inviter.persist()

        # idempotent - safe to ensure this on every call, not just when a family is first created
        await RoleService.assign_role(
            user_uuid=inviter.uuid, tenant_uuid=inviter.tenant_uuid, role_name=ROLE_GUARDIAN.name
        )
        return family

    @staticmethod
    async def attach_member(family: FamilyModel, target: UserModel, as_dependent: bool) -> None:
        """
        The shared "actually join" step, used by invitation acceptance. A target already
        belonging to a different family switches into this one instead of being rejected -
        every person still belongs to at most one family at a time, but membership can move.
        If the target was the last guardian of their previous family, everyone left behind
        there is promoted to guardian so that family isn't left unmanageable.
        """
        previous_family_uuid = target.family_uuid
        was_guardian_elsewhere = previous_family_uuid is not None and previous_family_uuid != family.uuid
        if was_guardian_elsewhere:
            was_guardian_elsewhere = await target.has_role(ROLE_GUARDIAN.name)

        target.family_uuid = family.uuid
        await target.persist()

        role_name = ROLE_DEPENDENT.name if as_dependent else ROLE_GUARDIAN.name
        other_role_name = ROLE_GUARDIAN.name if as_dependent else ROLE_DEPENDENT.name
        # Roles are assigned tenant-wide, not per-family, and assign_role never overwrites -
        # without this, a member switching families keeps whichever role they held in their
        # previous one alongside the new one, e.g. a former guardian joining as a dependent
        # would still pass require_guardian everywhere.
        await RoleService.remove_role(user_uuid=target.uuid, tenant_uuid=target.tenant_uuid, role_name=other_role_name)
        await RoleService.assign_role(user_uuid=target.uuid, tenant_uuid=target.tenant_uuid, role_name=role_name)

        if was_guardian_elsewhere:
            assert previous_family_uuid is not None
            await FamilyService._ensure_family_has_guardian(previous_family_uuid, target.tenant_uuid)

    @staticmethod
    async def _ensure_family_has_guardian(family_uuid: str, tenant_uuid: str) -> None:
        """
        Promotes every remaining member of a family to guardian if none of them already are
        one - the fallback for when a family's last guardian leaves by switching into another
        family. Promoting everyone rather than picking one avoids arbitrarily choosing among
        equally-plausible candidates.
        """
        members = await UserModel.get_list(where=UserModel.family_uuid == family_uuid, tenant_uuid=tenant_uuid)
        for member in members:
            if await member.has_role(ROLE_GUARDIAN.name):
                return

        for member in members:
            await RoleService.remove_role(user_uuid=member.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_DEPENDENT.name)
            await RoleService.assign_role(user_uuid=member.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_GUARDIAN.name)

    @staticmethod
    async def list_family_members(user: UserModel) -> Sequence[UserModel]:
        if not user.family_uuid:
            return []
        return await UserModel.get_list(where=UserModel.family_uuid == user.family_uuid, tenant_uuid=user.tenant_uuid)

    @staticmethod
    async def remove_dependent(guardian: UserModel, dependent_uuid: str) -> None:
        """
        Detaches a dependent from the family rather than deleting the account - the
        dependent may already have purchase/session history that should stay intact
        and attributable.
        """
        target = await UserModel.get_one_or_none(
            where=UserModel.uuid == dependent_uuid, tenant_uuid=guardian.tenant_uuid
        )
        if target is None or target.family_uuid != guardian.family_uuid:
            raise NotFoundException("Dependent not found in your family.")
        if not await target.has_role(ROLE_DEPENDENT.name):
            raise ForbiddenException("Only dependents can be removed this way.")

        target.family_uuid = None
        await target.persist()

    @staticmethod
    async def resolve_booking_beneficiary(target_user_uuid: str, caller: UserModel) -> UserModel:
        """
        Authorization for the booking beneficiary picker: a caller may act on behalf of an
        already-attached member of their own family, or someone they've just invited (a
        PENDING FamilyInvitationModel from their family) who hasn't accepted yet - booking a
        class doesn't require the invitee to already be part of the family, so checkout
        shouldn't have to wait on them clicking a confirmation email. A dependent may never
        act on behalf of anyone.
        """
        if await caller.has_role(ROLE_DEPENDENT.name):
            raise ForbiddenException("Dependent accounts cannot act on behalf of other family members.")
        if not caller.family_uuid:
            raise NotFoundException("You don't have a family yet.")

        target = await UserModel.get_one_or_none(
            where=UserModel.uuid == target_user_uuid, tenant_uuid=caller.tenant_uuid
        )
        if target is None:
            raise NotFoundException("That user is not part of your family.")

        if target.family_uuid == caller.family_uuid:
            return target

        # Lazy import: brickworks.auth depends on brickworks.common (not the other way
        # around), and importing brickworks.auth.models triggers brickworks/auth/__init__.py,
        # which pulls in brickconfig.py and everything it registers - a module-level import
        # here would be a circular import back into this very module.
        from brickworks.auth.models.family_invitation import FamilyInvitationModel, FamilyInvitationStatusEnum

        has_pending_invitation = await FamilyInvitationModel.get_one_or_none(
            where=(
                (FamilyInvitationModel.invited_user_uuid == target.uuid)
                & (FamilyInvitationModel.family_uuid == caller.family_uuid)
                & (FamilyInvitationModel.status == FamilyInvitationStatusEnum.PENDING)
            ),
            tenant_uuid=caller.tenant_uuid,
        )
        if has_pending_invitation:
            return target
        raise NotFoundException("That user is not part of your family.")
