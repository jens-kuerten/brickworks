from enum import StrEnum

JWT_SCOPE = "full"
# Refresh tokens are JWTs too; a distinct scope keeps them from being accepted as access tokens
REFRESH_JWT_SCOPE = "refresh"


class LocaleEnum(StrEnum):
    EN = "en"
    DE = "de"
    SR = "sr"
