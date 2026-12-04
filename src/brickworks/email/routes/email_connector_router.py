from fastapi import APIRouter, Depends, Response

from brickworks.common.dependencies.user import UserModel, user_with_role
from brickworks.core.exceptions import NotFoundException
from brickworks.email.email import is_recipient_allowed
from brickworks.email.emailrenderer import send_email_with_template
from brickworks.email.exceptions import ConnectorTestRecipientNotAllowedException
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.roles import ROLE_EMAIL_MANAGER
from brickworks.email.schemas.email_connector_schemas import (
    EmailConnectorCreateRequest,
    EmailConnectorSchema,
    EmailConnectorUpdateRequest,
)
from brickworks.email.services.email_connector_service import EmailConnectorService

email_connector_router = r = APIRouter(prefix="/connectors", tags=["email"])


async def _get_connector_or_404(connector_uuid: str, tenant_uuid: str) -> EmailConnectorModel:
    connector = await EmailConnectorModel.get_one_or_none(
        where=(EmailConnectorModel.uuid == connector_uuid),
        tenant_uuid=tenant_uuid,
    )
    if not connector:
        raise NotFoundException("Email connector not found.")
    return connector


@r.get("/", summary="List own tenant's email connectors")
async def list_connectors(
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> list[EmailConnectorSchema]:
    connectors = await EmailConnectorModel.get_list(
        order_by=EmailConnectorModel.provider.asc(),
        tenant_uuid=user.tenant_uuid,
    )
    return [EmailConnectorSchema.from_model(c) for c in connectors]


@r.post("/", summary="Add an email connector")
async def create_connector(
    request: EmailConnectorCreateRequest,
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> EmailConnectorSchema:
    connector = await EmailConnectorService.create(
        tenant_uuid=user.tenant_uuid,
        provider=request.provider,
        credentials=request.credentials,
        sender=request.sender,
        is_active=request.is_active,
    )
    return EmailConnectorSchema.from_model(connector)


@r.get("/{connector_uuid}", summary="Get an email connector")
async def get_connector(
    connector_uuid: str,
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> EmailConnectorSchema:
    connector = await _get_connector_or_404(connector_uuid, user.tenant_uuid)
    return EmailConnectorSchema.from_model(connector)


@r.patch("/{connector_uuid}", summary="Update an email connector")
async def update_connector(
    connector_uuid: str,
    request: EmailConnectorUpdateRequest,
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> EmailConnectorSchema:
    connector = await _get_connector_or_404(connector_uuid, user.tenant_uuid)
    connector = await EmailConnectorService.update(
        connector,
        credentials=request.credentials,
        sender=request.sender,
        is_active=request.is_active,
    )
    return EmailConnectorSchema.from_model(connector)


@r.delete("/{connector_uuid}", summary="Delete an email connector")
async def delete_connector(
    connector_uuid: str,
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> Response:
    connector = await _get_connector_or_404(connector_uuid, user.tenant_uuid)
    await connector.delete()
    return Response(status_code=204)


@r.post("/{connector_uuid}/test", summary="Send a test email through this connector to the current user")
async def send_test_email(
    connector_uuid: str,
    user: UserModel = Depends(user_with_role(ROLE_EMAIL_MANAGER.name)),  # noqa: B008
) -> Response:
    # Goes through this connector even while it's inactive, so an admin can check it before switching over.
    connector = await _get_connector_or_404(connector_uuid, user.tenant_uuid)
    if not is_recipient_allowed(user.email):
        raise ConnectorTestRecipientNotAllowedException()
    await send_email_with_template(
        user,
        "email_connector_test.jinja2",
        context={"provider": connector.provider, "from_email": connector.from_email},
        connector=connector,
    )
    return Response(status_code=204)
