from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from brickworks.common.models.user_model import UserModel
from brickworks.common.services.role_service import RoleService
from brickworks.core.exceptions import DuplicateException
from brickworks.email import email as email_module
from brickworks.email.exceptions import InvalidEmailCredentialsException
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.roles import ROLE_EMAIL_MANAGER
from brickworks.email.schemas.email_connector_schemas import EmailConnectorSchema
from brickworks.email.services.email_connector_service import EmailConnectorService
from brickworks.email.transports.mailjet_transport import MailjetTransport
from brickworks.email.transports.smtp_transport import SmtpTransport
from tests.brickworks.common.util import create_test_tenant, create_testuser, get_auth_headers

SENDER = {"from_email": "office@tenant.example", "from_name": "Tenant Office"}
SMTP_CREDENTIALS = {"host": "smtp.tenant.example", "username": "u", "password": "p"}
MAILJET_PAYLOAD = {"provider": "mailjet", "credentials": {"api_key": "key", "api_secret": "secret"}, "sender": SENDER}
SMTP_PAYLOAD = {"provider": "smtp", "credentials": SMTP_CREDENTIALS, "sender": SENDER}


@pytest.fixture(autouse=True)
def verify() -> Iterator[tuple[AsyncMock, AsyncMock]]:
    with (
        patch.object(MailjetTransport, "verify", new_callable=AsyncMock) as mailjet,
        patch.object(SmtpTransport, "verify", new_callable=AsyncMock) as smtp,
    ):
        yield mailjet, smtp


async def _create_email_manager(tenant_uuid: str) -> tuple[UserModel, dict[str, str]]:
    user = await create_testuser(tenant_uuid=tenant_uuid, first_name="Email", last_name="Manager")
    await RoleService.assign_role(user_uuid=user.uuid, tenant_uuid=tenant_uuid, role_name=ROLE_EMAIL_MANAGER.name)
    return user, await get_auth_headers(user)


async def _create(client: AsyncClient, headers: dict[str, str], payload: dict) -> EmailConnectorSchema:
    response = await client.post("email/connectors/", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return EmailConnectorSchema.model_validate(response.json())


async def test_create_and_list_connector(client: AsyncClient, verify: tuple[AsyncMock, AsyncMock]) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)

    response = await client.post("email/connectors/", json=MAILJET_PAYLOAD, headers=headers)
    assert response.status_code == 200
    assert "credentials" not in response.json()
    connector = EmailConnectorSchema.model_validate(response.json())
    assert connector.is_active is True
    assert connector.configured_fields == ["api_key", "api_secret"]
    assert connector.public_credentials == {}
    assert connector.sender.from_email == "office@tenant.example"
    verify[0].assert_awaited_once()

    list_response = await client.get("email/connectors/", headers=headers)
    assert [c["uuid"] for c in list_response.json()] == [connector.uuid]


async def test_create_rejects_missing_credentials(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)

    payload = {**MAILJET_PAYLOAD, "credentials": {"api_key": "key"}}
    response = await client.post("email/connectors/", json=payload, headers=headers)
    assert response.status_code == 422


async def test_create_rejects_unknown_provider(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)

    response = await client.post("email/connectors/", json={**MAILJET_PAYLOAD, "provider": "sendgrid"}, headers=headers)
    assert response.status_code == 422


async def test_create_rejects_duplicate_provider(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    await _create(client, headers, MAILJET_PAYLOAD)

    response = await client.post("email/connectors/", json=MAILJET_PAYLOAD, headers=headers)
    assert response.status_code == 409


async def test_create_rejected_by_live_verification_stores_nothing(
    client: AsyncClient, verify: tuple[AsyncMock, AsyncMock]
) -> None:
    verify[0].side_effect = InvalidEmailCredentialsException("not a validated sender")
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)

    response = await client.post("email/connectors/", json=MAILJET_PAYLOAD, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "not a validated sender"
    assert await EmailConnectorModel.get_list(tenant_uuid=tenant_uuid) == []


async def test_activating_a_connector_deactivates_the_other(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    mailjet = await _create(client, headers, MAILJET_PAYLOAD)
    smtp = await _create(client, headers, SMTP_PAYLOAD)

    connectors = {c["provider"]: c for c in (await client.get("email/connectors/", headers=headers)).json()}
    assert connectors["mailjet"]["is_active"] is False
    assert connectors["smtp"]["is_active"] is True

    response = await client.patch(f"email/connectors/{mailjet.uuid}", json={"is_active": True}, headers=headers)
    assert response.json()["is_active"] is True
    smtp_response = await client.get(f"email/connectors/{smtp.uuid}", headers=headers)
    assert smtp_response.json()["is_active"] is False


async def test_update_merges_credentials_and_reverifies(
    client: AsyncClient, verify: tuple[AsyncMock, AsyncMock]
) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, SMTP_PAYLOAD)
    verify[1].reset_mock()

    response = await client.patch(
        f"email/connectors/{created.uuid}", json={"credentials": {"port": "465"}}, headers=headers
    )
    assert response.status_code == 200
    verify[1].assert_awaited_once()
    connector = await EmailConnectorModel.get_by_uuid(created.uuid)
    assert connector
    assert connector.credentials == {**SMTP_CREDENTIALS, "port": "465"}
    # host/port/username are handed back for the edit form, the password never is
    assert response.json()["public_credentials"] == {"host": "smtp.tenant.example", "username": "u", "port": "465"}


async def test_update_replaces_sender_as_a_whole(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    payload = {**SMTP_PAYLOAD, "sender": {**SENDER, "reply_to_email": "reply@tenant.example"}}
    created = await _create(client, headers, payload)
    assert created.sender.reply_to_email == "reply@tenant.example"

    new_sender = {"from_email": "hello@tenant.example", "from_name": "Hello"}
    response = await client.patch(f"email/connectors/{created.uuid}", json={"sender": new_sender}, headers=headers)
    assert response.json()["sender"] == {**new_sender, "reply_to_email": None}


async def test_failed_reverification_leaves_connector_unchanged(
    client: AsyncClient, verify: tuple[AsyncMock, AsyncMock]
) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, MAILJET_PAYLOAD)
    verify[0].side_effect = InvalidEmailCredentialsException("not a validated sender")

    new_sender = {"from_email": "other@elsewhere.example", "from_name": "Other"}
    response = await client.patch(f"email/connectors/{created.uuid}", json={"sender": new_sender}, headers=headers)
    assert response.status_code == 422
    get_response = await client.get(f"email/connectors/{created.uuid}", headers=headers)
    assert get_response.json()["sender"]["from_email"] == "office@tenant.example"


async def test_delete_connector(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, MAILJET_PAYLOAD)

    response = await client.delete(f"email/connectors/{created.uuid}", headers=headers)
    assert response.status_code == 204
    assert await EmailConnectorModel.get_list(tenant_uuid=tenant_uuid) == []


async def test_requires_email_manager_role(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    headers = await get_auth_headers(user)

    response = await client.get("email/connectors/", headers=headers)
    assert response.status_code == 403


async def test_other_tenants_connector_is_not_found(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    other_tenant_uuid = await create_test_tenant(name="other", domain="other.example.com")
    _, other_headers = await _create_email_manager(other_tenant_uuid)
    created = await _create(client, other_headers, MAILJET_PAYLOAD)

    assert (await client.get(f"email/connectors/{created.uuid}", headers=headers)).status_code == 404
    assert (await client.delete(f"email/connectors/{created.uuid}", headers=headers)).status_code == 404


async def test_test_email_goes_through_that_connector(client: AsyncClient, mock_send_email: AsyncMock) -> None:
    tenant_uuid = await create_test_tenant()
    user, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, {**MAILJET_PAYLOAD, "is_active": False})

    response = await client.post(f"email/connectors/{created.uuid}/test", headers=headers)
    assert response.status_code == 204
    (call,) = mock_send_email.await_args_list
    kwargs = call.kwargs
    assert kwargs["recipient_email"] == user.email
    assert kwargs["connector"].uuid == created.uuid


async def test_test_email_refuses_when_allowlist_would_skip_it(
    client: AsyncClient, mock_send_email: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(email_module.settings, "EMAIL_RECIPIENT_ALLOWLIST", "@somewhere-else.example")
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, MAILJET_PAYLOAD)

    response = await client.post(f"email/connectors/{created.uuid}/test", headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"][0]["type"] == "TEST_RECIPIENT_NOT_ALLOWED"
    mock_send_email.assert_not_called()


async def test_blank_credential_value_clears_the_field(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, {**SMTP_PAYLOAD, "credentials": {**SMTP_CREDENTIALS, "port": "465"}})

    response = await client.patch(
        f"email/connectors/{created.uuid}", json={"credentials": {"port": ""}}, headers=headers
    )
    assert response.status_code == 200
    assert "port" not in response.json()["configured_fields"]


async def test_clearing_a_required_credential_is_rejected(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    _, headers = await _create_email_manager(tenant_uuid)
    created = await _create(client, headers, SMTP_PAYLOAD)

    response = await client.patch(
        f"email/connectors/{created.uuid}", json={"credentials": {"username": ""}}, headers=headers
    )
    assert response.status_code == 422


async def test_lost_activation_race_is_a_conflict_not_a_500(monkeypatch: pytest.MonkeyPatch) -> None:
    tenant_uuid = await create_test_tenant()

    async def connector(provider: str, is_active: bool) -> EmailConnectorModel:
        return await EmailConnectorModel(
            tenant_uuid=tenant_uuid,
            provider=provider,
            from_email="a@tenant.example",
            from_name="A",
            credentials={},
            is_active=is_active,
        ).persist()

    await connector("smtp", is_active=True)
    mailjet = await connector("mailjet", is_active=False)

    # simulate a concurrent request having activated smtp after this one looked up the active connector
    monkeypatch.setattr(EmailConnectorService, "get_active", AsyncMock(return_value=None))
    with pytest.raises(DuplicateException):
        await EmailConnectorService.activate(mailjet)
