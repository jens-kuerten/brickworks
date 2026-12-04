from collections.abc import Sequence

from sqlalchemy import delete, insert, select

from brickworks.common.dependencies.user import UserModel
from brickworks.common.models.user_model import UserFlattenedRoleModel, UserRoleModel
from brickworks.common.role_registry import role_registry
from brickworks.core import db


class RoleService:
    @staticmethod
    async def get_effective_roles(user_uuid: str, tenant_uuid: str) -> Sequence[str]:
        flattened_roles = await UserFlattenedRoleModel.get_list_by_user_uuid(
            user_uuid=user_uuid, tenant_uuid=tenant_uuid
        )
        return [fr.role_name for fr in flattened_roles]

    @staticmethod
    async def assign_role(user_uuid: str, tenant_uuid: str, role_name: str) -> None:
        """
        Assign a role to the user.
        """
        role = role_registry.get_role(role_name)
        if not role:
            raise ValueError(f"Role '{role_name}' does not exist in the registry.")

        existing_role = await UserRoleModel.get_one_or_none(
            where=(UserRoleModel.user_uuid == user_uuid) & (UserRoleModel.role_name == role.name),
            tenant_uuid=tenant_uuid,
        )
        if existing_role:
            return  # Role already assigned

        user_role = UserRoleModel(
            user_uuid=user_uuid,
            role_name=role.name,
            description=role.description,
            tenant_uuid=tenant_uuid,
        )
        await user_role.persist()
        await RoleService._recalculate_flattened_roles(user_uuid=user_uuid, tenant_uuid=tenant_uuid)

    @staticmethod
    async def remove_role(user_uuid: str, tenant_uuid: str, role_name: str) -> None:
        """
        Remove a role from the user.
        """
        await db.session.execute(
            delete(UserRoleModel).where(
                (UserRoleModel.user_uuid == user_uuid)
                & (UserRoleModel.role_name == role_name)
                & (UserRoleModel.tenant_uuid == tenant_uuid)
            )
        )
        await db.session.flush()
        await RoleService._recalculate_flattened_roles(user_uuid=user_uuid, tenant_uuid=tenant_uuid)

    @staticmethod
    async def _recalculate_flattened_roles(user_uuid: str, tenant_uuid: str) -> None:
        """
        Recalculate the flattened roles for the user based on assigned roles and role inheritance.
        """
        assigned_roles = await UserRoleModel.get_list(
            where=(UserRoleModel.user_uuid == user_uuid), tenant_uuid=tenant_uuid
        )
        all_role_names: set[str] = set()

        for user_role in assigned_roles:
            role = role_registry.get_role(user_role.role_name)
            if role:
                inherited_roles = role.get_all_inherited_roles()
                all_role_names.update(inherited_roles)
            # If role is None, it means the role was removed from the registry
            # We skip it here, and it will be cleaned up during rebuild_all_flattened_roles

        # Clear existing flattened roles
        await db.session.execute(
            delete(UserFlattenedRoleModel).where(
                (UserFlattenedRoleModel.user_uuid == user_uuid) & (UserFlattenedRoleModel.tenant_uuid == tenant_uuid)
            )
        )

        # Add new flattened roles
        if all_role_names:  # Add this check
            flattened_roles: list[dict[str, str]] = []
            for role_name in all_role_names:
                flattened_roles.append({"user_uuid": user_uuid, "role_name": role_name, "tenant_uuid": tenant_uuid})
            await db.session.execute(insert(UserFlattenedRoleModel), flattened_roles)

        await db.session.flush()

    @staticmethod
    async def rebuild_all_flattened_roles(batch_size: int = 1000) -> int:
        """
        Rebuild flattened roles for ALL users in batches.
        Returns the number of users processed.
        Call this when role hierarchy changes.
        """
        total_processed = 0
        offset = 0

        while True:
            # Get users in batches
            result = await db.session.execute(
                select(UserModel.uuid, UserModel.tenant_uuid).limit(batch_size).offset(offset)
            )
            users = result.all()

            if not users:
                break  # No more users

            for user_uuid, tenant_uuid in users:
                # Get assigned roles for this user
                assigned_roles = await UserRoleModel.get_list(
                    where=(UserRoleModel.user_uuid == user_uuid), tenant_uuid=tenant_uuid
                )

                all_role_names: set[str] = set()
                for user_role in assigned_roles:
                    role = role_registry.get_role(user_role.role_name)
                    if role:
                        inherited_roles = role.get_all_inherited_roles()
                        all_role_names.update(inherited_roles)
                    else:
                        # Role no longer exists in code - remove it from the user
                        await db.session.execute(
                            delete(UserRoleModel).where(
                                (UserRoleModel.user_uuid == user_uuid)
                                & (UserRoleModel.role_name == user_role.role_name)
                                & (UserRoleModel.tenant_uuid == tenant_uuid)
                            )
                        )

                # Clear existing flattened roles for this user
                await db.session.execute(
                    delete(UserFlattenedRoleModel).where(
                        (UserFlattenedRoleModel.user_uuid == user_uuid)
                        & (UserFlattenedRoleModel.tenant_uuid == tenant_uuid)
                    )
                )

                # Add new flattened roles
                if all_role_names:
                    flattened_roles = [
                        {"user_uuid": user_uuid, "role_name": role_name, "tenant_uuid": tenant_uuid}
                        for role_name in all_role_names
                    ]
                    await db.session.execute(insert(UserFlattenedRoleModel), flattened_roles)

            await db.session.flush()  # Flush after each batch
            total_processed += len(users)
            offset += batch_size

        return total_processed
