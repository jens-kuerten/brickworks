from fastapi import status

from brickworks.core.exceptions import CustomException


class SendingEmailFailedException(CustomException):
    """
    Exception raised when sending an email fails.
    """

    type: str = "EMAIL_FAILED"
    status_code: int = 500


class ConnectorTestRecipientNotAllowedException(CustomException):
    """The connector test email would be silently skipped by EMAIL_RECIPIENT_ALLOWLIST, so reporting success would
    wrongly confirm the connector works."""

    type: str = "TEST_RECIPIENT_NOT_ALLOWED"
    status_code: int = status.HTTP_409_CONFLICT
    msg: str = "Your email address is not on this server's EMAIL_RECIPIENT_ALLOWLIST, so no test email can be sent."


class InvalidEmailCredentialsException(CustomException):
    """Raised when an email connector's credentials are malformed, rejected by the provider, or not allowed to send
    as the connector's from address."""

    type: str = "INVALID_EMAIL_CREDENTIALS"
    status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT
