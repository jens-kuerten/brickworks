import logging
import sys

import typer
import uvicorn

from brickworks.config import get_bricks
from brickworks.core.constants import BASE_DIR
from brickworks.core.server import create_app
from brickworks.mason.auth_app import auth_app
from brickworks.mason.brick_app import brick_app
from brickworks.mason.db_app import db_app
from brickworks.mason.role_app import role_app
from brickworks.mason.tenant_app import tenant_app

logging.basicConfig(level=logging.INFO)

app = typer.Typer(no_args_is_help=True)

sys.path.append(str(BASE_DIR))

app.add_typer(db_app, name="db", help="Database commands")
app.add_typer(brick_app, name="brick", help="Brick management commands")
app.add_typer(tenant_app, name="tenant", help="Tenant management commands")
app.add_typer(role_app, name="role", help="Role management commands")
app.add_typer(auth_app, name="auth", help="Auth shortcuts")


@app.command()
def runserver(host: str = "0.0.0.0", port: int = 8000) -> None:  # nosec
    server = create_app(run_background_services=False)
    uvicorn.run(server, host=host, port=port)


def main() -> None:
    get_bricks()
    app()
