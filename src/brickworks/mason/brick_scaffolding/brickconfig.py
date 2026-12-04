from brickworks import BrickConfig, BrickworksApp

from .routes import router


class MyBrick(BrickConfig):
    module_id = "app.mybrick"
    depends_on = ["brickworks.auth"]

    def init_app(self, app: BrickworksApp) -> None:
        app.include_router(router)
