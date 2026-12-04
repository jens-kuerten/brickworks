from datetime import timedelta
from urllib.parse import urlencode

from brickworks.auth.brickconfig import BrickworksAuth
from brickworks.auth.env import settings
from brickworks.auth.exceptions import InvalidVerificationCode
from brickworks.auth.models.verification import VerificationModel
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.config import get_brick
from brickworks.core.env import settings as core_settings
from brickworks.email.emailrenderer import send_email_with_template


def _tenant_link(tenant: TenantModel, route: str, **query: str) -> str:
    scheme = "https" if core_settings.USE_HTTPS else "http"
    link = f"{scheme}://{tenant.domain}/{route.strip('/')}"
    if query:
        link += "?" + urlencode(query)
    return link


class CredentialService:
    """
    Deals with managing authentication via credentials (email/password)
    """

    @staticmethod
    async def get_email_verification_code(email: str, tenant_uuid: str) -> str:
        """
        Generate and return an email verification code for the user.
        """
        verification = await VerificationModel.create(
            tenant_uuid=tenant_uuid,
            scope="email",
            value=email,
            ttl=timedelta(hours=settings.EMAIL_VERIFY_CODE_TTL_HOURS),
        )
        return verification.code

    @staticmethod
    async def verify_email(code: str) -> UserModel:
        verification = await VerificationModel.verify_code(tenant_uuid=None, code=code, scope="email", invalidate=True)
        if not verification:
            raise InvalidVerificationCode

        user = await UserModel.get_one_or_none(
            where=(UserModel.email == verification.value), tenant_uuid=verification.tenant_uuid
        )
        if not user:
            raise InvalidVerificationCode

        user.email_verified = True
        await user.persist()
        return user

    @staticmethod
    async def get_email_verification_link(email: str, tenant_uuid: str) -> str:
        tenant = await TenantModel.get_one_or_none(where=TenantModel.uuid == tenant_uuid)
        if not tenant:
            # this should never happen
            raise ValueError(f"Tenant {tenant_uuid} not found!")
        brick = get_brick(BrickworksAuth)
        code = await CredentialService.get_email_verification_code(email=email, tenant_uuid=tenant_uuid)
        return _tenant_link(tenant, brick.email_verify_route, code=code)

    @staticmethod
    async def send_email_verification_mail(user: UserModel) -> None:
        verification_link = await CredentialService.get_email_verification_link(
            email=user.email, tenant_uuid=user.tenant_uuid
        )

        await send_email_with_template(
            user=user,
            template_name="bw_email_verification.jinja2",
            context={"user": user, "verification_link": verification_link},
        )

    @staticmethod
    async def get_password_reset_link(email: str, tenant_uuid: str) -> str:
        tenant = await TenantModel.get_one_or_none(where=TenantModel.uuid == tenant_uuid)
        if not tenant:
            # this should never happen
            raise ValueError(f"Tenant {tenant_uuid} not found!")
        brick = get_brick(BrickworksAuth)
        verification = await VerificationModel.create(
            tenant_uuid=tenant_uuid,
            scope="password_reset",
            value=email,
            ttl=timedelta(hours=settings.PASSWORD_RESET_CODE_TTL_HOURS),
        )
        return _tenant_link(tenant, brick.password_reset_route, code=verification.code)

    @staticmethod
    async def send_password_reset_email(user: UserModel) -> None:
        reset_link = await CredentialService.get_password_reset_link(email=user.email, tenant_uuid=user.tenant_uuid)

        await send_email_with_template(
            user=user,
            template_name="bw_password_reset.jinja2",
            context={"user": user, "reset_link": reset_link},
        )

    @staticmethod
    async def verify_password_reset_code(code: str) -> UserModel:
        verification = await VerificationModel.verify_code(
            tenant_uuid=None, code=code, scope="password_reset", invalidate=True
        )
        if not verification:
            raise InvalidVerificationCode

        user = await UserModel.get_one_or_none(
            where=(UserModel.email == verification.value), tenant_uuid=verification.tenant_uuid
        )
        if not user:
            raise InvalidVerificationCode

        return user

    @staticmethod
    async def get_magic_login_link(user: UserModel, redirect_to: str | None = None) -> str:
        tenant = await TenantModel.get_one_or_none(where=TenantModel.uuid == user.tenant_uuid)
        if not tenant:
            raise ValueError(f"Tenant {user.tenant_uuid} not found!")
        brick = get_brick(BrickworksAuth)
        session = await AuthSessionModel.create(user_uuid=user.uuid, tenant_uuid=user.tenant_uuid)
        verification = await VerificationModel.create(
            tenant_uuid=user.tenant_uuid,
            scope="session",
            value=session.uuid,
            ttl=timedelta(minutes=15),
        )
        query = {"code": verification.code}
        if redirect_to:
            query["redirect_to"] = redirect_to
        return _tenant_link(tenant, brick.magic_login_route, **query)

    @staticmethod
    async def send_magic_login_email(
        user: UserModel, redirect_to: str | None = None, is_registration: bool = False
    ) -> None:
        magic_link = await CredentialService.get_magic_login_link(user, redirect_to=redirect_to)

        await send_email_with_template(
            user=user,
            template_name="bw_magic_login.jinja2",
            context={"user": user, "magic_link": magic_link, "is_registration": is_registration},
        )
