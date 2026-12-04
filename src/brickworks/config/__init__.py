import importlib.util
import logging
import os
import sys
from abc import ABC
from functools import lru_cache
from types import ModuleType
from typing import TYPE_CHECKING, Any, ParamSpec

from fastapi import FastAPI
from starlette.middleware import _MiddlewareFactory

if TYPE_CHECKING:
    from brickworks.common.schemas.configuration_schema import ConfigurationBaseSchema

logger = logging.getLogger(__name__)
P = ParamSpec("P")

_BW_MIDDLEWARES_ATTR = "bw_middlewares_attr"


class BrickworksApp(FastAPI):
    def add_middleware(
        self,
        middleware_class: _MiddlewareFactory[P],
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> None:
        if not hasattr(self, _BW_MIDDLEWARES_ATTR):
            setattr(self, _BW_MIDDLEWARES_ATTR, [])
        _bw_middlewares: list[tuple[_MiddlewareFactory[P], Any, Any]] = getattr(self, _BW_MIDDLEWARES_ATTR)
        _bw_middlewares.append((middleware_class, args, kwargs))

    def compile_middleware(self) -> None:
        bw_middlewares: list[tuple[Any, Any, Any]] = getattr(self, _BW_MIDDLEWARES_ATTR, [])

        for bw_middleware in bw_middlewares.__reversed__():
            logger.info(f"added middleware {bw_middleware[0]}, {bw_middleware[1]}, {bw_middleware[2]}")
            super().add_middleware(bw_middleware[0], *bw_middleware[1], **bw_middleware[2])


class BrickConfig(ABC):
    module_id: str
    depends_on: list[str] = []
    configurations: list["ConfigurationBaseSchema"] = []

    def init_app(self, app: BrickworksApp) -> None:  # noqa: B027
        """
        Overwrite this to add e.g. routers or middleware to the app.
        Note: Middlewares are executed in the order they are added, NOT in reverse
        (as would be normally the case with FastAPI)
        """
        pass


def _get_config_module() -> ModuleType:
    """
    tries to load the appconfig from either BW_CONFIG_PATH or the cwd
    """
    config_path = os.environ.get("BW_CONFIG_PATH", None) or os.getcwd() + "/bricks.py"
    spec = importlib.util.spec_from_file_location("brickworks_config", config_path)
    if not spec:
        raise ValueError(f"Could not find {config_path}")
    config = importlib.util.module_from_spec(spec)
    sys.modules["brickworks_config"] = config
    if not spec.loader:
        raise ValueError(f"Failed to load {config_path}")
    spec.loader.exec_module(config)
    return config


@lru_cache
def get_bricks() -> list[BrickConfig]:
    config = _get_config_module()

    return resolve_brick_dependencies(bricks=config.BRICKS)


def get_brick[T: BrickConfig](cls: type[T]) -> T:  # noqa: UP047
    """
    Returns the instanciated brick config from the currently registered Bricks.
    Will raise a ValueError if the Brick config is not registered or of the wrong class.
    """
    brick = next((brick for brick in get_bricks() if brick.module_id == cls.module_id), None)
    if not brick:
        raise ValueError(f"Brick config {cls} is not registered!")
    if not isinstance(brick, cls):
        raise ValueError(
            f"Brick with module_id {brick.module_id} is of wrong class! Expected {cls} but got {brick.__class__}."
        )
    return brick


def resolve_brick_dependencies(bricks: list[BrickConfig]) -> list[BrickConfig]:
    """
    Resolve brick dependencies using topological sort.
    Returns bricks in dependency order (dependencies first).
    Raises ValueError if circular dependencies are detected.
    """
    # Create a mapping from module_id to brick
    brick_map: dict[str, BrickConfig] = {brick.module_id: brick for brick in bricks}

    # Build adjacency list and in-degree count
    adjacency: dict[str, list[str]] = {brick.module_id: [] for brick in bricks}
    in_degree: dict[str, int] = {brick.module_id: 0 for brick in bricks}

    for brick in bricks:
        for dependency in brick.depends_on:
            if dependency not in brick_map:
                raise ValueError(
                    f"Brick {brick.module_id} depends on {dependency}, but {dependency} is not loaded. Skipping."
                )
            adjacency[dependency].append(brick.module_id)
            in_degree[brick.module_id] += 1

    # Kahn's algorithm for topological sort
    queue: list[str] = [module_id for module_id, degree in in_degree.items() if degree == 0]
    sorted_ids: list[str] = []

    while queue:
        current = queue.pop(0)
        sorted_ids.append(current)

        for neighbor in adjacency[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    # Check for circular dependencies
    if len(sorted_ids) != len(bricks):
        remaining = [module_id for module_id, degree in in_degree.items() if degree > 0]
        raise ValueError(f"Circular dependency detected among bricks: {remaining}")

    # Return bricks in resolved order
    return [brick_map[module_id] for module_id in sorted_ids]
