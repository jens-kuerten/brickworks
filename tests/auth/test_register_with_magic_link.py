import re
from unittest import mock
from urllib.parse import unquote

from httpx import AsyncClient

from brickworks.auth.schemas.auth_schemas import RegisterWithMagicLinkRequest, TokenRequest, TokenResponse
from brickworks.common.models.user_model import UserModel
from tests.brickworks.common.util import create_test_tenant, create_testuser

ORIGIN_HEADERS = {"origin": "https://example.com"}


async def test_register_with_magic_link_creates_passwordless_user_and_sends_email(client: AsyncClient) -> None:
    tenant_uuid = await create_test_tenant()

    payload = RegisterWithMagicLinkRequest(
        given_name="New",
        family_name="Parent",
        email="new-parent@example.com",
        redirect_to="/book/some-uuid?date=2026-08-20&slot=2026-08-20T10%3A00%3A00Z&host=host-uuid",
    )
    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post(
            "/auth/register-with-magic-link", json=payload.model_dump(), headers=ORIGIN_HEADERS
        )
    assert response.status_code == 200

    user = await UserModel.get_one_or_none(where=UserModel.email == "new-parent@example.com", tenant_uuid=tenant_uuid)
    assert user is not None
    assert user.given_name == "New"
    assert user.family_name == "Parent"
    assert user.hashed_password is None
    assert user.email_verified is False

    send_email.assert_called_once()
    body_html = send_email.call_args.kwargs["body_html"]

    code_match = re.search(r"code=([a-zA-Z0-9-_]+)", body_html)
    assert code_match is not None
    code = code_match.group(1)

    redirect_match = re.search(r"redirect_to=([^&\"'\s]+)", body_html)
    assert redirect_match is not None
    assert unquote(redirect_match.group(1)) == payload.redirect_to

    # The code exchanges for real tokens - proves the link actually logs the user in.
    token_response = await client.post("/auth/token", json=TokenRequest(code=code).model_dump(), headers=ORIGIN_HEADERS)
    assert token_response.status_code == 200
    tokens = TokenResponse.model_validate(token_response.json())
    assert tokens.access_token


async def test_register_with_magic_link_reuses_existing_user_without_overwriting_name(
    client: AsyncClient,
) -> None:
    tenant_uuid = await create_test_tenant()
    existing = await create_testuser(tenant_uuid=tenant_uuid, first_name="Existing", last_name="Guardian")

    payload = RegisterWithMagicLinkRequest(
        given_name="Someone",
        family_name="Else",
        email=existing.email,
    )
    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post(
            "/auth/register-with-magic-link", json=payload.model_dump(), headers=ORIGIN_HEADERS
        )
    assert response.status_code == 200
    send_email.assert_called_once()

    refreshed = await UserModel.get_by_uuid(existing.uuid)
    assert refreshed is not None
    assert refreshed.given_name == "Existing"
    assert refreshed.family_name == "Guardian"

    all_users = await UserModel.get_list(where=UserModel.email == existing.email, tenant_uuid=tenant_uuid)
    assert len(all_users) == 1
