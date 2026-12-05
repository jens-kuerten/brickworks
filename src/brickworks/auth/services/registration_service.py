from brickworks.auth.constants import SELF_REGISTRATION_CONFIG_KEY
from brickworks.auth.exceptions import RegistrationDisabledException
from brickworks.common.services.configuration_service import ConfigurationService


class RegistrationService:
    @staticmethod
    async def is_self_registration_enabled(tenant_uuid: str) -> bool:
        config = await ConfigurationService.get_configuration(tenant_uuid=tenant_uuid, key=SELF_REGISTRATION_CONFIG_KEY)
        return config.value == "true"

    @staticmethod
    async def ensure_self_registration_enabled(tenant_uuid: str) -> None:
        """Raise RegistrationDisabledException unless people may create their own accounts in this tenant."""
        if not await RegistrationService.is_self_registration_enabled(tenant_uuid):
            raise RegistrationDisabledException
