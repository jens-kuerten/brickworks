from brickworks import BrickConfig, BrickworksApp
from brickworks.auth.services import family_invitation_expiry_service  # noqa: F401 - Import to register cronjob

__all__ = ["BrickworksAuth"]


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
    ) -> None:
        super().__init__()
        self.email_verify_route = email_verify_route
        self.password_reset_route = password_reset_route
        self.magic_login_route = magic_login_route
        self.family_invitation_route = family_invitation_route
        self.magic_login_redirect = magic_login_redirect

    def init_app(self, app: BrickworksApp) -> None:
        from .routes import router

        app.include_router(router)
