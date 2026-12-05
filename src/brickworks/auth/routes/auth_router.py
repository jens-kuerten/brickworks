import logging

from fastapi import APIRouter, Depends, HTTPException
from limits import RateLimitItemPerMinute

from brickworks.auth.credentials import hash_password, verify_password
from brickworks.auth.env import settings
from brickworks.auth.exceptions import EmailNotVerifiedException, InvalidVerificationCode
from brickworks.auth.models import VerificationModel
from brickworks.auth.schemas.auth_schemas import (
    LoginRequest,
    RegisterUserRequest,
    RegisterWithMagicLinkRequest,
    ResetPasswordRequest,
    SendMagicLinkRequest,
    SendPasswordResetRequest,
    SendVerificationLinkRequest,
    TokenRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from brickworks.auth.services.credential_service import CredentialService
from brickworks.auth.services.registration_service import RegistrationService
from brickworks.common.dependencies.user import get_client_ip, get_current_session, get_tenant
from brickworks.common.exceptions import UnauthorizedException
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.core.exceptions import DuplicateException, RateLimitException
from brickworks.core.ratelimit import limiter
from brickworks.utils.timeutils import now_utc

logger = logging.getLogger(__name__)
auth_router = r = APIRouter(prefix="/auth", tags=["auth"])


login_limit = RateLimitItemPerMinute(10, 1)
token_limit = RateLimitItemPerMinute(30, 1)
verification_request_limit = RateLimitItemPerMinute(5, 1)
reset_password_limit = RateLimitItemPerMinute(5, 1)

login_limit_ip = RateLimitItemPerMinute(100, 1)
token_limit_ip = RateLimitItemPerMinute(50, 1)
verification_request_limit_ip = RateLimitItemPerMinute(50, 1)
registration_limit_ip = RateLimitItemPerMinute(50, 1)
reset_password_limit_ip = RateLimitItemPerMinute(50, 1)
magic_link_limit = RateLimitItemPerMinute(5, 1)
magic_link_limit_ip = RateLimitItemPerMinute(50, 1)
register_magic_link_limit = RateLimitItemPerMinute(5, 1)


@r.post("/logout")
async def logout(session: AuthSessionModel = Depends(get_current_session)) -> dict[str, str]:
    """
    Invalidate the current session
    """
    await session.delete()
    return {"detail": "Logged out"}


@r.post(
    "/token",
)
async def get_token(request: TokenRequest, client_ip: str | None = Depends(get_client_ip)) -> TokenResponse:
    """
    Exchange a refresh token or auth code for a new set of tokens.
    """
    if client_ip and not await limiter.hit(token_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many token requests from this IP. Please try again later.")

    if request.code:
        verification_model = await VerificationModel.verify_code(code=request.code, tenant_uuid=None, scope="session")
        if not verification_model:
            raise UnauthorizedException
        session = await AuthSessionModel.get_one_or_none(
            where=(AuthSessionModel.uuid == verification_model.value), tenant_uuid=None
        )
        is_previous_token = False
    elif request.refresh_token:
        session, is_previous_token = await AuthSessionModel.from_refresh_token(request.refresh_token)
    else:
        raise HTTPException(status_code=400, detail="Either code or refresh_token must be provided.")

    if not session:
        raise UnauthorizedException
    if session.expires_at < now_utc():
        logger.info(f"Session {session.uuid} has expired.")
        raise UnauthorizedException

    if not await limiter.hit(token_limit, str(session.uuid)):
        raise RateLimitException("Too many token requests. Please try again later.")

    token = await session.get_token(is_previous_token=is_previous_token)
    return TokenResponse.model_validate(token)


@r.post("/request-verification-link")
async def request_verification_link(
    request: SendVerificationLinkRequest,
    client_ip: str | None = Depends(get_client_ip),
    tenant: TenantModel = Depends(get_tenant),
) -> dict[str, str]:
    """
    Request a new email verification link to be sent to the user's email.
    """
    if not await limiter.hit(verification_request_limit, str(request.email)):
        raise RateLimitException("Too many verification requests. Please try again later.")
    if client_ip and not await limiter.hit(verification_request_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many verification requests from this IP. Please try again later.")

    user = await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid)
    if not user:
        return {}

    await CredentialService.send_email_verification_mail(user)
    return {}


@r.post("/request-password-reset-link")
async def request_password_reset_link(
    request: SendPasswordResetRequest,
    client_ip: str | None = Depends(get_client_ip),
    tenant: TenantModel = Depends(get_tenant),
) -> dict[str, str]:
    """
    Request a password reset link to be sent to the user's email.
    """
    if not await limiter.hit(reset_password_limit, str(request.email)):
        raise RateLimitException("Too many password reset requests. Please try again later.")
    if client_ip and not await limiter.hit(reset_password_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many password reset requests from this IP. Please try again later.")

    user = await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid)
    if not user:
        return {}

    await CredentialService.send_password_reset_email(user)
    return {}


@r.post("/reset-password")
async def reset_password(
    request: ResetPasswordRequest, client_ip: str | None = Depends(get_client_ip)
) -> dict[str, str]:
    """
    Reset a user's password using a reset code.
    """
    if client_ip and not await limiter.hit(reset_password_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many password reset attempts from this IP. Please try again later.")

    user = await CredentialService.verify_password_reset_code(code=request.code)
    if not user:
        raise InvalidVerificationCode

    user.hashed_password = hash_password(request.new_password)
    await user.persist()
    return {"detail": "Password reset successfully."}


@r.post("/verify")
async def verify_email(request: VerifyEmailRequest, client_ip: str | None = Depends(get_client_ip)) -> dict[str, str]:
    """
    Verify a user's email using a verification code
    """
    if client_ip and not await limiter.hit(verification_request_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many verification attempts from this IP. Please try again later.")

    await CredentialService.verify_email(code=request.code)
    return {"detail": "Email verified successfully."}


@r.post("/register")
async def register_user(
    request: RegisterUserRequest,
    client_ip: str | None = Depends(get_client_ip),
    tenant: TenantModel = Depends(get_tenant),
) -> dict[str, str]:
    """
    Register a new user.
    """
    if not await limiter.hit(registration_limit_ip, str(request.email)):
        raise RateLimitException("Too many registration attempts for this email. Please try again later.")
    if client_ip and not await limiter.hit(registration_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many registration attempts from this IP. Please try again later.")

    await RegistrationService.ensure_self_registration_enabled(tenant.uuid)

    if await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid):
        raise DuplicateException("A user with this email already exists.")

    user = await UserModel.create(
        email=request.email,
        given_name=request.given_name,
        family_name=request.family_name,
        password=request.password,
        locale=request.locale,
        tenant_uuid=tenant.uuid,
        email_verified=not settings.REQUIRE_EMAIL_VALIDATION,
    )
    if settings.REQUIRE_EMAIL_VALIDATION:
        await CredentialService.send_email_verification_mail(user)
    return {"detail": "User registered successfully."}


@r.post("/login")
async def login_user(
    request: LoginRequest, client_ip: str | None = Depends(get_client_ip), tenant: TenantModel = Depends(get_tenant)
) -> TokenResponse:
    """
    Login an existing user.
    """
    if not await limiter.hit(login_limit, str(request.email)):
        raise RateLimitException("Too many login attempts. Please try again later.")
    if client_ip and not await limiter.hit(login_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many login attempts from this IP. Please try again later.")

    user = await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid)
    if not user or not user.hashed_password:
        raise UnauthorizedException

    if not verify_password(request.password, user.hashed_password):
        raise UnauthorizedException

    if not user.email_verified:
        raise EmailNotVerifiedException

    session = await AuthSessionModel.create(user_uuid=user.uuid, tenant_uuid=tenant.uuid)
    token = await session.get_token()
    return TokenResponse.model_validate(token)


@r.post("/request-magic-link")
async def request_magic_link(
    request: SendMagicLinkRequest,
    client_ip: str | None = Depends(get_client_ip),
    tenant: TenantModel = Depends(get_tenant),
) -> dict[str, str]:
    """
    Send a magic login link to the user's email. The link contains a one-time
    code that can be exchanged for tokens via POST /auth/token.
    """
    if not await limiter.hit(magic_link_limit, str(request.email)):
        raise RateLimitException("Too many magic link requests. Please try again later.")
    if client_ip and not await limiter.hit(magic_link_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many magic link requests from this IP. Please try again later.")

    user = await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid)
    if not user:
        return {}

    await CredentialService.send_magic_login_email(user)
    return {}


@r.post("/register-with-magic-link")
async def register_with_magic_link(
    request: RegisterWithMagicLinkRequest,
    client_ip: str | None = Depends(get_client_ip),
    tenant: TenantModel = Depends(get_tenant),
) -> dict[str, str]:
    """
    Passwordless self-registration: creates the user if none exists yet for this email
    (an existing account is reused as-is, its name left untouched), then sends a magic
    login link. Doubles as a login for a returning email - functionally fine, since the
    point is just to get the caller authenticated, however that email is already known.
    """
    if not await limiter.hit(register_magic_link_limit, str(request.email)):
        raise RateLimitException("Too many registration attempts for this email. Please try again later.")
    if client_ip and not await limiter.hit(registration_limit_ip, f"ip:{client_ip}"):
        raise RateLimitException("Too many registration attempts from this IP. Please try again later.")

    user = await UserModel.get_one_or_none(where=(UserModel.email == request.email), tenant_uuid=tenant.uuid)
    is_new_user = user is None
    if not user:
        if not await RegistrationService.is_self_registration_enabled(tenant.uuid):
            # Behave like /request-magic-link for unknown emails: silently do nothing, so the
            # response never reveals whether an account exists.
            return {}
        user = await UserModel.create(
            given_name=request.given_name,
            family_name=request.family_name,
            email=request.email,
            password=None,
            email_verified=False,
            tenant_uuid=tenant.uuid,
        )

    await CredentialService.send_magic_login_email(user, redirect_to=request.redirect_to, is_registration=is_new_user)
    return {}
