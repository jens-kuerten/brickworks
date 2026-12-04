import asyncio

import typer

from brickworks.common.models import TenantModel
from brickworks.core.database_session import db

tenant_app = typer.Typer(no_args_is_help=True)


async def _create(name: str, domain: str, description: str = "") -> None:
    async with db():
        await TenantModel.create(name=name, domain=domain, description=description)


@tenant_app.command()
def create(name: str, domain: str, description: str = "") -> None:
    """Create a new tenant."""
    asyncio.run(_create(name, domain, description))
    typer.echo(f"Created tenant: {name} with domain: {domain}")
