from brickworks import BrickConfig, BrickworksApp
from brickworks.core.database_session import DBSessionMiddleware

from .routes import app_router


class BrickworksCore(BrickConfig):
    module_id = "brickworks.core"
    depends_on = []

    def init_app(self, app: BrickworksApp) -> None:
        app.include_router(app_router)
        app.add_middleware(DBSessionMiddleware)
