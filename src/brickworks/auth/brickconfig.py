from brickworks import BrickConfig, BrickworksApp
from brickworks.auth.constants import SELF_REGISTRATION_CONFIG_KEY
from brickworks.auth.services import family_invitation_expiry_service  # noqa: F401 - Import to register cronjob
from brickworks.common.schemas.configuration_schema import ConfigurationBaseSchema, ConfigurationType

__all__ = ["BrickworksAuth"]


def _self_registration_config(default: bool) -> ConfigurationBaseSchema:
    return ConfigurationBaseSchema(
        type=ConfigurationType.BOOLEAN,
        key=SELF_REGISTRATION_CONFIG_KEY,
        description=(
            "Allow people to create their own account (registration form, passwordless registration, "
            "first-time OIDC login). When off, only users created by an admin can log in."
        ),
        default="true" if default else "false",
        read_role=None,
        write_role="admin",
    )


class BrickworksAuth(BrickConfig):
    module_id = "brickworks.auth"
    depends_on = ["brickworks.core", "brickworks.common"]

    def __init__(
        self,
        email_verify_route: str,
        password_reset_route: str,
        magic_login_route: str,
        family_invitation_route: str,
        magic_login_redirect: str = "/app",
        self_registration_default: bool = True,
    ) -> None:
        """
        self_registration_default: default of the per-tenant 'bw_self_registration_enabled' setting.
        Invite-only apps pass False; admins can still change it per tenant.
        """
        super().__init__()
        self.configurations = [_self_registration_config(self_registration_default)]
        self.email_verify_route = email_verify_route
        self.password_reset_route = password_reset_route
        self.magic_login_route = magic_login_route
        self.family_invitation_route = family_invitation_route
        self.magic_login_redirect = magic_login_redirect

    def init_app(self, app: BrickworksApp) -> None:
        from .routes import router

        app.include_router(router)
