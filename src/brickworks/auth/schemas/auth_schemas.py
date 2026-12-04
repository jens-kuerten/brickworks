from typing import Annotated

from pydantic import EmailStr, StringConstraints

from brickworks.common.constants import LocaleEnum
from brickworks.common.models.session_model import TokenSchema
from brickworks.core.schemas.base_schema import BaseSchema


class TokenRequest(BaseSchema):
    refresh_token: str | None = None
    code: str | None = None


class TokenResponse(TokenSchema):
    pass


class RegisterUserRequest(BaseSchema):
    given_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    family_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    locale: LocaleEnum


class SendFamilyInvitationRequest(BaseSchema):
    given_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    family_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    email: EmailStr
    as_dependent: bool


class VerifyEmailRequest(BaseSchema):
    code: str


class SendVerificationLinkRequest(BaseSchema):
    email: EmailStr


class SendPasswordResetRequest(BaseSchema):
    email: EmailStr


class ResetPasswordRequest(BaseSchema):
    code: str
    new_password: Annotated[str, StringConstraints(min_length=8, max_length=128)]


class LoginRequest(BaseSchema):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1)]


class SendMagicLinkRequest(BaseSchema):
    email: EmailStr


class RegisterWithMagicLinkRequest(BaseSchema):
    given_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    family_name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    email: EmailStr
    redirect_to: str | None = None
