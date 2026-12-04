from collections.abc import AsyncIterable
from datetime import timedelta
from unittest import mock

import pytest
from httpx import AsyncClient

from brickworks.common.env import settings
from brickworks.common.jwt import generate_jwt, validate_jwt
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.user_model import UserModel
from brickworks.core.ratelimit import limits_storage
from brickworks.utils.timeutils import now_utc
from tests.brickworks.common.util import create_test_tenant, create_testuser

HEADERS = {"origin": "https://example.com"}


@pytest.fixture(autouse=True)
async def reset_rate_limits() -> AsyncIterable[None]:
    # /auth/token is rate limited per IP, and these tests call it a lot
    await limits_storage.reset()
    yield


async def _login(client: AsyncClient) -> tuple[UserModel, dict[str, str]]:
    tenant_uuid = await create_test_tenant()
    user = await create_testuser(tenant_uuid=tenant_uuid)
    response = await client.post("/auth/login", json={"email": user.email, "password": "password"}, headers=HEADERS)
    assert response.status_code == 200
    return user, response.json()


async def _refresh(client: AsyncClient, refresh_token: str) -> tuple[int, dict[str, str]]:
    response = await client.post("/auth/token", json={"refresh_token": refresh_token}, headers=HEADERS)
    return response.status_code, response.json()


def _jti(refresh_token: str) -> str | int | None:
    return validate_jwt(refresh_token).get("jti")


def _after_grace_period() -> mock._patch:  # type: ignore[type-arg]
    return mock.patch(
        "brickworks.common.models.session_model.now_utc",
        return_value=now_utc() + timedelta(seconds=settings.REFRESH_TOKEN_GRACE_PERIOD_SECONDS + 1),
    )


async def test_refresh_token_rotation_and_grace_period(client: AsyncClient) -> None:
    _, tokens = await _login(client)
    refresh_token_1 = tokens["refresh_token"]

    status, tokens = await _refresh(client, refresh_token_1)
    assert status == 200
    refresh_token_2 = tokens["refresh_token"]
    assert _jti(refresh_token_2) != _jti(refresh_token_1)  # rotated

    # The previous token keeps working within the grace period and yields the current token, without rotating
    status, tokens = await _refresh(client, refresh_token_1)
    assert status == 200
    assert _jti(tokens["refresh_token"]) == _jti(refresh_token_2)

    # The current token rotates as usual
    status, tokens = await _refresh(client, refresh_token_2)
    assert status == 200
    assert _jti(tokens["refresh_token"]) != _jti(refresh_token_2)


async def test_refresh_token_reuse_revokes_session(client: AsyncClient) -> None:
    _, tokens = await _login(client)
    refresh_token_1 = tokens["refresh_token"]
    session_uuid = validate_jwt(refresh_token_1)["session_uuid"]

    status, tokens = await _refresh(client, refresh_token_1)
    assert status == 200
    refresh_token_2 = tokens["refresh_token"]

    with _after_grace_period():
        status, _ = await _refresh(client, refresh_token_1)
    assert status == 401

    # The session is gone, so the current token is useless as well
    assert (
        await AuthSessionModel.get_one_or_none(where=(AuthSessionModel.uuid == session_uuid), tenant_uuid=None) is None
    )
    status, _ = await _refresh(client, refresh_token_2)
    assert status == 401


async def test_unverifiable_refresh_token_does_not_revoke_session(client: AsyncClient) -> None:
    user, tokens = await _login(client)
    payload = validate_jwt(tokens["refresh_token"])

    # A token naming the session but not signed by us must not be able to revoke it
    forged = await generate_jwt(
        scopes=["refresh"],
        sub=user.uuid,
        session_uuid=str(payload["session_uuid"]),
        tenant_uuid=str(payload["tenant_uuid"]),
        jti="guessed",
    )
    forged = forged[: forged.rindex(".")] + ".invalidsignature"
    for bad_token in (forged, "not-a-jwt"):
        status, _ = await _refresh(client, bad_token)
        assert status == 401

    status, _ = await _refresh(client, tokens["refresh_token"])
    assert status == 200


async def test_refresh_token_is_not_an_access_token(client: AsyncClient) -> None:
    _, tokens = await _login(client)

    response = await client.get(
        "/common/users/by-uuid/me", headers={**HEADERS, "Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert response.status_code == 401


async def test_refresh_token_of_logged_out_session(client: AsyncClient) -> None:
    _, tokens = await _login(client)

    response = await client.post(
        "/auth/logout", headers={**HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert response.status_code == 200

    status, _ = await _refresh(client, tokens["refresh_token"])
    assert status == 401
