from functools import lru_cache

from brickworks.common.models.configuration_model import ConfigurationModel
from brickworks.common.models.file_model import FileModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.schemas.configuration_schema import (
    ConfigurationBaseSchema,
    ConfigurationSchema,
    ConfigurationType,
)
from brickworks.config import get_bricks
from brickworks.core.exceptions import NotFoundException


class ConfigurationService:
    @lru_cache
    @staticmethod
    def collect_configurations_from_modules() -> dict[str, ConfigurationBaseSchema]:
        # Implementation for collecting configurations from modules
        return {config.key: config for brick in get_bricks() for config in brick.configurations}

    @staticmethod
    async def _fetch_configurations_from_db(tenant_uuid: str) -> dict[str, ConfigurationModel]:
        """Fetch existing configurations from the database for the given tenant.
        Returns a dictionary mapping configuration keys to ConfigurationModel instances.
        """
        configs = await ConfigurationModel.get_list(tenant_uuid=tenant_uuid)
        return {config.key: config for config in configs}

    @staticmethod
    async def db_config_to_schema(
        config_model: ConfigurationModel, module_config: ConfigurationBaseSchema
    ) -> ConfigurationSchema:
        """Convert a ConfigurationModel from the database and a module ConfigurationBaseSchema
        into a ConfigurationSchema.
        """
        file_url: str | None = None
        if module_config.type == ConfigurationType.FILE and config_model.value:
            # the value for file configurations is a file UUID
            # we want to fill the file_url
            file_model = (
                await FileModel.get_one_or_none(where=(FileModel.uuid == config_model.value), tenant_uuid=None)
                if config_model.value
                else None
            )
            file_url = ""
            if file_model:
                # private bucket: short-lived download URL (whoever may read the configuration may get the file)
                file_url = file_model.public_url or await file_model.get_presigned_read_url()

        return ConfigurationSchema(
            uuid=config_model.uuid,
            key=module_config.key,
            type=module_config.type,
            description=module_config.description,
            default=module_config.default,
            read_role=module_config.read_role,
            write_role=module_config.write_role,
            value=config_model.value,
            file_url=file_url,
        )

    @staticmethod
    async def get_configurations(tenant_uuid: str) -> dict[str, ConfigurationSchema]:
        module_configs = ConfigurationService.collect_configurations_from_modules()
        db_configs = await ConfigurationService._fetch_configurations_from_db(tenant_uuid)

        configurations_dict: dict[str, ConfigurationSchema] = {}

        for module_config in module_configs.values():
            if not db_configs.get(module_config.key):
                # if the configuration does not exist in the database, we create a default one
                default_config_model = await ConfigurationModel(
                    key=module_config.key, value=module_config.default, tenant_uuid=tenant_uuid
                ).persist()
                db_configs[module_config.key] = default_config_model
            configurations_dict[module_config.key] = await ConfigurationService.db_config_to_schema(
                db_configs[module_config.key], module_config
            )
        return configurations_dict

    @staticmethod
    async def get_configuration(tenant_uuid: str, key: str) -> ConfigurationSchema:
        module_configs = ConfigurationService.collect_configurations_from_modules()
        if key not in module_configs:
            raise NotFoundException(f"Configuration with key '{key}' does not exist.")

        configuration_model = await ConfigurationModel.get_one_or_none(
            where=(ConfigurationModel.key == key), tenant_uuid=tenant_uuid
        )
        if configuration_model is None:
            # create default configuration if not exists
            configuration_model = await ConfigurationModel(
                key=key, value=module_configs[key].default, tenant_uuid=tenant_uuid
            ).persist()

        configuration = await ConfigurationService.db_config_to_schema(configuration_model, module_configs[key])

        return configuration

    @staticmethod
    async def set_configuration(tenant_uuid: str, key: str, value: str) -> None:
        # first we check if the configuration key exists in a module
        module_configs = ConfigurationService.collect_configurations_from_modules()
        if key not in module_configs:
            raise NotFoundException(f"Configuration with key '{key}' does not exist.")
        module_config = module_configs[key]

        if module_config.type == ConfigurationType.FILE:
            # for file configurations, we expect that the configuration model already exists
            # (because the file needs to be attached to it)
            configuration_model = await ConfigurationModel.get_one_or_none(
                where=(ConfigurationModel.key == key), tenant_uuid=tenant_uuid
            )
            if configuration_model is None:
                raise NotFoundException(f"Can't set file configuration '{key}' because it does not exist.")

            await configuration_model.set_file_value(file_uuid=value)
        else:
            # update or create the configuration in the database
            configuration_model = await ConfigurationModel.get_one_or_none(
                where=(ConfigurationModel.key == key), tenant_uuid=tenant_uuid
            )
            if configuration_model is None:
                # create new configuration
                await ConfigurationModel(key=key, value=value, tenant_uuid=tenant_uuid).persist()
            else:
                # update existing configuration
                configuration_model.value = value
                await configuration_model.persist()

    @staticmethod
    async def get_configurations_by_user(user: UserModel | None, tenant_uuid: str) -> dict[str, ConfigurationSchema]:
        user_effective_roles: list[str] = list(await user.get_effective_roles()) if user else []
        all_configurations = await ConfigurationService.get_configurations(tenant_uuid)
        filtered_configurations: dict[str, ConfigurationSchema] = {}
        for key, config in all_configurations.items():
            if (
                config.read_role is None
                or config.read_role in user_effective_roles
                or config.write_role in user_effective_roles
            ):
                filtered_configurations[key] = config
        return filtered_configurations

    @staticmethod
    async def can_user_modify_configuration(user: UserModel, key: str) -> bool:
        user_effective_roles = await user.get_effective_roles()
        configurations_from_modules = ConfigurationService.collect_configurations_from_modules()
        if key not in configurations_from_modules:
            raise ValueError(f"Configuration with key '{key}' does not exist.")
        config = configurations_from_modules[key]
        if config.write_role is None:
            return True
        return config.write_role in user_effective_roles

    @staticmethod
    async def can_user_view_configuration(user: UserModel | None, key: str) -> bool:
        user_effective_roles: list[str] = list(await user.get_effective_roles()) if user else []
        configurations_from_modules = ConfigurationService.collect_configurations_from_modules()
        if key not in configurations_from_modules:
            raise ValueError(f"Configuration with key '{key}' does not exist.")
        config = configurations_from_modules[key]
        if config.read_role is None:
            return True
        return config.read_role in user_effective_roles or config.write_role in user_effective_roles
