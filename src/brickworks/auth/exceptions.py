from fastapi import status

from brickworks.core.exceptions import CustomException


class EmailNotVerifiedException(CustomException):
    type: str = "EMAIL_NOT_VERIFIED"
    status_code: int = status.HTTP_423_LOCKED


class InvalidVerificationCode(CustomException):
    type: str = "UNAUTHORIZED"
    status_code: int = status.HTTP_401_UNAUTHORIZED


class RegistrationDisabledException(CustomException):
    """Raised when someone tries to create their own account while self-registration is off for the tenant."""

    type: str = "REGISTRATION_DISABLED"
    status_code: int = status.HTTP_403_FORBIDDEN
    msg: str = "Registration is disabled. Ask an administrator to create an account for you."


class PendingInvitationExistsException(CustomException):
    type: str = "PENDING_INVITATION_EXISTS"
    status_code: int = status.HTTP_409_CONFLICT
