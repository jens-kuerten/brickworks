import logging

import brickworks.email.roles  # noqa: F401 - Import to register roles
from brickworks import BrickConfig, BrickworksApp
from brickworks.email.env import settings

logger = logging.getLogger(__name__)


class BrickworksEmail(BrickConfig):
    module_id = "brickworks.email"
    depends_on = ["brickworks.core", "brickworks.common"]

    def init_app(self, app: BrickworksApp) -> None:
        from .routes import email_router

        app.include_router(email_router)
        if settings.EMAIL_RECIPIENT_ALLOWLIST.strip():
            # loud on purpose: a forgotten allowlist on a production instance silently drops every email
            logger.warning(
                f"EMAIL_RECIPIENT_ALLOWLIST is set - only sending email to: {settings.EMAIL_RECIPIENT_ALLOWLIST}"
            )
