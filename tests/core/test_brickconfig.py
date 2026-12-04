import pytest

from brickworks.config import BrickConfig, resolve_brick_dependencies


class TestBrickA(BrickConfig):
    module_id = "A"
    depends_on = []


class TestBrickB(BrickConfig):
    module_id = "B"
    depends_on = ["A"]


class TestBrickC(BrickConfig):
    module_id = "C"
    depends_on = ["A"]


class TestBrickCCircular(BrickConfig):
    module_id = "C"
    depends_on = ["D"]


class TestBrickD(BrickConfig):
    module_id = "D"
    depends_on = ["B", "C"]


class TestBrickResolution:
    def test_resolve_brick_dependencies(self) -> None:
        bricks: list[BrickConfig] = [TestBrickB(), TestBrickC(), TestBrickD(), TestBrickA()]
        resolved_bricks = resolve_brick_dependencies(bricks)

        assert resolved_bricks[0].module_id == "A"
        assert resolved_bricks[1].module_id == "B"
        assert resolved_bricks[2].module_id == "C"
        assert resolved_bricks[3].module_id == "D"

    def test_resolve_brick_dependencies_circular(self) -> None:
        # module C has a circular dependency with D
        bricks: list[BrickConfig] = [TestBrickB(), TestBrickCCircular(), TestBrickD(), TestBrickA()]
        with pytest.raises(ValueError):
            resolve_brick_dependencies(bricks)

    def test_resolve_brick_dependencies_missing(self) -> None:
        # module C is missing...
        bricks: list[BrickConfig] = [TestBrickB(), TestBrickD(), TestBrickA()]
        with pytest.raises(ValueError):
            resolve_brick_dependencies(bricks)
