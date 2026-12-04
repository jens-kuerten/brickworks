from fastapi import status

from brickworks.core.exceptions import CustomException


class UnauthorizedException(CustomException):
    type: str = "UNAUTHORIZED"
    status_code: int = status.HTTP_401_UNAUTHORIZED


class ForbiddenException(CustomException):
    type: str = "FORBIDDEN"
    status_code: int = status.HTTP_403_FORBIDDEN


class InvalidDomainException(CustomException):
    type: str = "INVALID_DOMAIN"
    status_code: int = status.HTTP_400_BAD_REQUEST
