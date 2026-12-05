from typing import Any
from unittest import mock

from httpx import AsyncClient

from brickworks.auth.constants import SELF_REGISTRATION_CONFIG_KEY
from brickworks.auth.exceptions import RegistrationDisabledException
from brickworks.auth.oidc.base_provider import OIDCProviderBase
from brickworks.common.models.user_model import UserModel
from brickworks.common.services.configuration_service import ConfigurationService
from tests.common.util import create_test_tenant, create_testuser

ORIGIN_HEADERS = {"origin": "https://example.com"}

REGISTER_PAYLOAD = {
    "given_name": "New",
    "family_name": "Person",
    "email": "new.person@example.com",
    "password": "a-long-password-123",
    "locale": "en",
}


async def _disable_self_registration(tenant_uuid: str) -> None:
    await ConfigurationService.set_configuration(
        tenant_uuid=tenant_uuid, key=SELF_REGISTRATION_CONFIG_KEY, value="false"
    )


async def _user_exists(tenant_uuid: str, email: str) -> bool:
    return await UserModel.get_one_or_none(where=UserModel.email == email, tenant_uuid=tenant_uuid) is not None


async def test_register_allowed_by_default(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    response = await client.post("/auth/register", json=REGISTER_PAYLOAD, headers=ORIGIN_HEADERS)
    assert response.status_code == 200
    assert await _user_exists(tenant_uuid, REGISTER_PAYLOAD["email"])


async def test_register_refused_when_disabled(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _disable_self_registration(tenant_uuid)

    response = await client.post("/auth/register", json=REGISTER_PAYLOAD, headers=ORIGIN_HEADERS)

    assert response.status_code == 403
    assert response.json()["detail"][0]["type"] == "REGISTRATION_DISABLED"
    assert not await _user_exists(tenant_uuid, REGISTER_PAYLOAD["email"])


async def test_register_with_magic_link_silently_skips_unknown_email_when_disabled(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _disable_self_registration(tenant_uuid)
    payload = {"given_name": "New", "family_name": "Person", "email": "new.person@example.com"}

    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post("/auth/register-with-magic-link", json=payload, headers=ORIGIN_HEADERS)

    # same response as for an existing user, so it doesn't reveal which emails have accounts
    assert response.status_code == 200
    assert not await _user_exists(tenant_uuid, payload["email"])
    send_email.assert_not_called()


async def test_register_with_magic_link_still_logs_in_existing_user_when_disabled(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()
    await _disable_self_registration(tenant_uuid)
    existing = await create_testuser(tenant_uuid=tenant_uuid, first_name="Existing", last_name="User")
    payload = {"given_name": "Ignored", "family_name": "Ignored", "email": existing.email}

    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post("/auth/register-with-magic-link", json=payload, headers=ORIGIN_HEADERS)

    assert response.status_code == 200
    send_email.assert_called_once()


class _FakeProvider(OIDCProviderBase):
    def __init__(self) -> None:  # skip registering a real OAuth client
        self.name = "fake"

    async def create_user_from_userinfo(self, userinfo: dict[str, Any], tenant_uuid: str) -> UserModel:
        return await UserModel.create(
            given_name="Oidc", family_name="User", email=userinfo["email"], tenant_uuid=tenant_uuid
        )

    async def create_account_from_userinfo(self, user: UserModel, id_token: dict[str, Any], tenant_uuid: str) -> None:
        return None


def _id_token(email: str) -> dict[str, Any]:
    return {"userinfo": {"sub": f"sub-{email}", "email": email}}


async def test_oidc_first_login_refused_when_disabled() -> None:
    tenant_uuid = await create_test_tenant()
    await _disable_self_registration(tenant_uuid)

    try:
        await _FakeProvider().get_or_create_user_from_id_token(_id_token("stranger@example.com"), tenant_uuid)
        raise AssertionError("expected RegistrationDisabledException")
    except RegistrationDisabledException:
        pass
    assert not await _user_exists(tenant_uuid, "stranger@example.com")


async def test_oidc_login_of_existing_user_works_when_disabled() -> None:
    tenant_uuid = await create_test_tenant()
    await _disable_self_registration(tenant_uuid)
    existing = await create_testuser(tenant_uuid=tenant_uuid)

    user = await _FakeProvider().get_or_create_user_from_id_token(_id_token(existing.email), tenant_uuid)

    assert user.uuid == existing.uuid


def test_self_registration_default_is_configurable() -> None:
    from brickworks.auth import BrickworksAuth

    routes = {
        "email_verify_route": "/v",
        "password_reset_route": "/r",
        "magic_login_route": "/m",
        "family_invitation_route": "/f",
    }
    assert BrickworksAuth(**routes).configurations[0].default == "true"
    assert BrickworksAuth(**routes, self_registration_default=False).configurations[0].default == "false"
