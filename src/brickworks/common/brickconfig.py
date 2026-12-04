from brickworks import BrickConfig, BrickworksApp
from brickworks.common.schemas.configuration_schema import ConfigurationBaseSchema, ConfigurationType
from brickworks.common.services import file_cleanup_service  # noqa: F401 - Import to register cronjobs


class BrickworksCommon(BrickConfig):
    module_id = "brickworks.common"
    depends_on = ["brickworks.core"]
    configurations = [
        ConfigurationBaseSchema(
            type=ConfigurationType.STRING,
            key="bw_company_name",
            description="The name of the company using Brickworks.",
            default="No name",
            read_role=None,
            write_role="admin",
        ),
        ConfigurationBaseSchema(
            type=ConfigurationType.FILE,
            key="bw_logo",
            description="The logo of the company using Brickworks.",
            default="",
            read_role=None,
            write_role="admin",
        ),
        ConfigurationBaseSchema(
            type=ConfigurationType.FILE,
            key="bw_favicon",
            description="The favicon of the company using Brickworks.",
            default="",
            read_role=None,
            write_role="admin",
        ),
        ConfigurationBaseSchema(
            type=ConfigurationType.STRING,
            key="bw_theme",
            description="The theme of the Brickworks UI.",
            default="default",
            read_role=None,
            write_role="admin",
        ),
        ConfigurationBaseSchema(
            type=ConfigurationType.BOOLEAN,
            key="bw_family_accounts_enabled",
            description="Allow guardians to create and manage family/dependent accounts.",
            default="false",
            read_role=None,
            write_role="admin",
        ),
    ]

    def init_app(self, app: BrickworksApp) -> None:
        from .middleware import SessionMiddleware
        from .routes import router

        app.include_router(router)
        app.add_middleware(SessionMiddleware, cookie_name="session")
