from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from brickworks.common.models.file_model import FileModel, WithFilesMixin
from brickworks.common.models.user_model import UserModel
from brickworks.common.models.with_tenant_base import WithTenantBaseDBModel
from brickworks.common.roles import ROLE_SUPERADMIN
from brickworks.core.exceptions import NotFoundException


class ConfigurationModel(WithFilesMixin, WithTenantBaseDBModel):
    __tablename__ = "bw_configurations"
    key: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[str] = mapped_column(String, default=None, nullable=False)

    __table_args__ = (UniqueConstraint("key", "tenant_uuid", name="uq_configuration_key_tenant"),)

    @classmethod
    async def can_upload(cls, user: UserModel, file_model: FileModel) -> bool:
        # superadmins can access configurations across tenants
        tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
        configuration_model = await cls.get_one_or_none(
            where=(cls.uuid == file_model.parent_object_uuid), tenant_uuid=tenant_uuid
        )
        if configuration_model is None:
            raise NotFoundException("Configuration not found.")

        from brickworks.common.services.configuration_service import ConfigurationService

        return await ConfigurationService.can_user_modify_configuration(user, configuration_model.key)

    @classmethod
    async def can_delete(cls, user: UserModel, file_model: FileModel) -> bool:
        # superadmins can access configurations across tenants
        tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
        configuration_model = await cls.get_one_or_none(
            where=(cls.uuid == file_model.parent_object_uuid), tenant_uuid=tenant_uuid
        )
        if configuration_model is None:
            raise NotFoundException("Configuration not found.")
        if configuration_model.value == file_model.uuid:
            # cannot delete the file if it is currently set as the configuration value
            return False

        from brickworks.common.services.configuration_service import ConfigurationService

        return await ConfigurationService.can_user_modify_configuration(user, configuration_model.key)

    @classmethod
    async def can_list(cls, user: UserModel, parent_object_uuid: str) -> bool:
        # superadmins can access configurations across tenants
        tenant_uuid = None if await user.has_role(ROLE_SUPERADMIN.name) else user.tenant_uuid
        configuration_model = await cls.get_one_or_none(where=(cls.uuid == parent_object_uuid), tenant_uuid=tenant_uuid)
        if configuration_model is None:
            raise NotFoundException("Configuration not found.")
        from brickworks.common.services.configuration_service import ConfigurationService

        return await ConfigurationService.can_user_view_configuration(user, configuration_model.key)

    @classmethod
    async def can_get(cls, user: UserModel, file_model: FileModel) -> bool:
        return await cls.can_list(user, file_model.parent_object_uuid)

    async def set_file_value(self, file_uuid: str) -> None:
        if file_uuid:
            file = await FileModel.get_one_or_none(
                where=((FileModel.uuid == file_uuid) & (FileModel.parent_object_uuid == self.uuid)),
                tenant_uuid=self.tenant_uuid,
            )
            if not file:
                raise NotFoundException(f"File with UUID '{file_uuid}' not found for configuration '{self.key}'.")
        self.value = file_uuid

        # delete all other files associated with this configuration that are attached to the configuration
        where_clause = (
            (FileModel.parent_object_uuid == self.uuid) & (FileModel.uuid != file_uuid)
            if file_uuid
            else (FileModel.parent_object_uuid == self.uuid)
        )
        files = await FileModel.get_list(
            where=where_clause,
            tenant_uuid=self.tenant_uuid,
        )
        for f in files:
            await f.delete()
        await self.persist()
