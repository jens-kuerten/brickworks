import asyncio

import typer

from brickworks.common.models import TenantModel, UserModel
from brickworks.core.database_session import db

auth_app = typer.Typer(no_args_is_help=True)


async def _login_as(email: str, tenant_name: str | None) -> str:
    # Deferred import: CredentialService pulls in the email brick, which imports back from
    # brickworks.mason.cli — importing it at module load time here creates a circular import
    # since this module is itself imported from mason/cli.py (same pattern already used in
    # reservation_expiry_service.py for the same class of issue).
    from brickworks.auth.services.credential_service import CredentialService

    async with db():
        if tenant_name:
            tenant = await TenantModel.get_one_or_none(where=(TenantModel.name == tenant_name))
            if not tenant:
                typer.echo(f"Tenant '{tenant_name}' not found.")
                raise typer.Exit(code=1)
            user = await UserModel.get_one_or_none(where=(UserModel.email == email), tenant_uuid=tenant.uuid)
            if not user:
                typer.echo(f"User with email '{email}' not found in tenant '{tenant_name}'.")
                raise typer.Exit(code=1)
        else:
            matches = await UserModel.get_list(where=(UserModel.email == email), tenant_uuid=None)
            if not matches:
                typer.echo(f"No user found with email '{email}'.")
                raise typer.Exit(code=1)
            if len(matches) > 1:
                typer.echo(f"Email '{email}' exists in more than one tenant — pass --tenant to disambiguate.")
                raise typer.Exit(code=1)
            user = matches[0]

        return await CredentialService.get_magic_login_link(user)


@auth_app.command(name="login-as")
def login_as(
    email: str,
    tenant: str | None = typer.Option(
        None, help="Tenant name, only needed if the email exists in more than one tenant."
    ),
) -> None:
    """Print a one-time login link for the given user."""
    typer.echo(asyncio.run(_login_as(email, tenant)))
