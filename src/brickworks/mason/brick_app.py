import os
import subprocess  # nosec B404
from pathlib import Path

import typer

from brickworks.core.constants import BASE_DIR

brick_app = typer.Typer(no_args_is_help=True)


def _create_namespace_package(namespace: str) -> None:
    """
    Create a namespace package for the given namespace.
    Does nothing if the namespace already exists.
    """
    namespace_dir = os.path.join(BASE_DIR, namespace)
    if not os.path.exists(namespace_dir):
        os.makedirs(namespace_dir)
    if not os.path.exists(os.path.join(namespace_dir, "__init__.py")):
        with open(os.path.join(namespace_dir, "__init__.py"), "w"):
            pass


@brick_app.command()
def create(name: str, namespace: str = "app") -> None:
    """Create a new brick."""
    typer.echo(f"Creating brick: {namespace}.{name}")

    # make sure the namespace packages folder exists
    _create_namespace_package(namespace)

    # Create the brick directory
    brick_dir = f"{BASE_DIR}/{namespace}/{name}"
    try:
        p = Path(brick_dir)
        p.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        typer.echo(f"Path {brick_dir} already exists")
        return

    # copy the brick_scaffolding files
    scaffolding_dir = Path(__file__).parent / "brick_scaffolding"
    subprocess.run(["cp", "-r", f"{scaffolding_dir}/.", f"{brick_dir}/"], check=True)  # nosec

    typer.echo(f"Brick {namespace}.{name} created successfully.")
    typer.echo("Don't forget to register your brick in `bricks.py`")
