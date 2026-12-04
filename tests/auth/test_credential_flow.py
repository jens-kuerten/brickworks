import re
from unittest import mock

from httpx import AsyncClient

from brickworks.auth.schemas.auth_schemas import (
    LoginRequest,
    RegisterUserRequest,
    ResetPasswordRequest,
    SendPasswordResetRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from brickworks.common.constants import LocaleEnum
from brickworks.common.models.tenant_model import TenantModel


async def test_register_flow(
    client: AsyncClient,
) -> None:
    # Test user registration
    tenant = await TenantModel.create(name="unittest", domain="example.com")
    headers = {"Origin": f"https://{tenant.domain}"}
    register_payload = RegisterUserRequest(
        given_name="Test", family_name="User", email="test@example.com", password="password123", locale=LocaleEnum.EN
    )
    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post("/auth/register", json=register_payload.model_dump(), headers=headers)

    assert response.status_code == 200
    send_email.assert_called_once()
    sent_email_args = send_email.call_args.kwargs
    assert sent_email_args["recipient_email"] == "test@example.com"
    assert "?code=" in sent_email_args["body_html"]

    # try to extract the verification code from the email body using a regex
    match = re.search(r"code=([a-zA-Z0-9-_]+)", sent_email_args["body_html"])
    assert match is not None
    verification_code = match.group(1)
    assert verification_code

    # Test login before email verification
    login_payload = LoginRequest(email="test@example.com", password="password123")
    response = await client.post("/auth/login", json=login_payload.model_dump(), headers=headers)
    assert response.status_code == 423  # Locked due to unverified email

    # Test email verification
    verify_payload = VerifyEmailRequest(code=verification_code)
    response = await client.post("/auth/verify", json=verify_payload.model_dump(), headers=headers)
    assert response.status_code == 200

    # Test login with verified email
    login_payload = LoginRequest(email="test@example.com", password="password123")
    response = await client.post("/auth/login", json=login_payload.model_dump(), headers=headers)
    assert response.status_code == 200
    data = TokenResponse.model_validate(response.json())
    assert data.access_token
    assert data.refresh_token

    # Test login with wrong password
    login_payload = LoginRequest(email="test@example.com", password="wrongpassword")
    response = await client.post("/auth/login", json=login_payload.model_dump(), headers=headers)
    assert response.status_code == 401

    # request password reset
    reset_request_payload = SendPasswordResetRequest(email="test@example.com")
    with mock.patch("brickworks.email.emailrenderer.send_email") as send_email:
        response = await client.post(
            "/auth/request-password-reset-link", json=reset_request_payload.model_dump(), headers=headers
        )
        assert response.status_code == 200
        send_email.assert_called_once()
        sent_email_args = send_email.call_args.kwargs
        assert sent_email_args["recipient_email"] == "test@example.com"
        assert "?code=" in sent_email_args["body_html"]

        # try to extract the verification code from the email body using a regex
        match = re.search(r"code=([a-zA-Z0-9-_]+)", sent_email_args["body_html"])
        assert match is not None
        verification_code = match.group(1)
        assert verification_code

    # reset password
    reset_password_payload = ResetPasswordRequest(code=verification_code, new_password="newpassword123")
    response = await client.post("/auth/reset-password", json=reset_password_payload.model_dump(), headers=headers)
    assert response.status_code == 200

    # login with new password
    login_payload = LoginRequest(email="test@example.com", password="newpassword123")
    response = await client.post("/auth/login", json=login_payload.model_dump(), headers=headers)
    assert response.status_code == 200
    data = TokenResponse.model_validate(response.json())
    assert data.access_token
    assert data.refresh_token
