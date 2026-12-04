import asyncio

import typer

from brickworks.common.models import TenantModel, UserModel
from brickworks.common.role_registry import role_registry
from brickworks.common.services.role_service import RoleService
from brickworks.core.database_session import db

role_app = typer.Typer(no_args_is_help=True)


async def _rebuild_roles() -> None:
    async with db():
        await RoleService.rebuild_all_flattened_roles()


@role_app.command()
def rebuild_roles() -> None:
    """Rebuilds the roles cache for all users.
    This is required after each update that makes changes to roles."""
    asyncio.run(_rebuild_roles())
    typer.echo("Rebuilt role cache for all users.")


async def _assign_role(user_email: str, role_name: str, tenant_name: str) -> None:
    async with db():
        tenant = await TenantModel.get_one_or_none(where=(TenantModel.name == tenant_name))
        if not tenant:
            typer.echo(f"Tenant '{tenant_name}' not found.")
            typer.Exit(code=1)
            return
        user = await UserModel.get_one_or_none(where=(UserModel.email == user_email), tenant_uuid=tenant.uuid)
        if not user:
            typer.echo(f"User with email '{user_email}' not found in tenant '{tenant_name}'.")
            typer.Exit(code=1)
            return
        role = role_registry.get_role(role_name)
        if not role:
            typer.echo(f"Role '{role_name}' not found.")
            typer.Exit(code=1)
        await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant.uuid, role_name=role_name)


@role_app.command()
def assign(user_email: str, role_name: str, tenant_name: str) -> None:
    """Assigns a role to a user."""
    asyncio.run(_assign_role(user_email, role_name, tenant_name))
    typer.echo(f"Assigned role '{role_name}' to user '{user_email}' in tenant '{tenant_name}'.")


async def _list_roles(all: bool = False) -> None:  # noqa: A002
    async with db():
        roles = role_registry.get_all_roles()
        for role in roles.values():
            if role.visible_in_ui or all:
                typer.echo(f"Role: {role.name}, Description: {role.description}")


@role_app.command()
def list(all: bool = False) -> None:  # noqa: A001,A002
    """Lists all available roles."""
    asyncio.run(_list_roles(all=all))


async def _describe_role(role_name: str) -> None:
    async with db():
        role = role_registry.get_role(role_name)
        if not role:
            typer.echo(f"Role '{role_name}' not found.")
            typer.Exit(code=1)
            return
        typer.echo(f"Role: {role.name}")
        typer.echo(f"Description: {role.description}")
        inherited = role.get_all_inherited_roles()
        if role.name in inherited:
            # otherwise we would list the role itself as inherited
            inherited.remove(role.name)
        if inherited:
            typer.echo("Inherits roles:")
        for inherited_role in inherited:
            typer.echo(f"- {inherited_role}, {role_registry.get_role_or_raise(inherited_role).description}")


@role_app.command()
def describe(role_name: str) -> None:
    """Describes a role, including its inherited roles."""
    asyncio.run(_describe_role(role_name))
