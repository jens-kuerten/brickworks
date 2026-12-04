from pydantic import AnyUrl, BaseModel, EmailStr


class OIDCAddress(BaseModel):
    """
    OIDC Address Claim.
    https://openid.net/specs/openid-connect-core-1_0.html#StandardClaims
    """

    formatted: str | None = None
    street_address: str | None = None
    locality: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country: str | None = None


class OIDCUserInfo(BaseModel):
    """
    OIDC Standard Claims.
    https://openid.net/specs/openid-connect-core-1_0.html#StandardClaims

    Note: The standard claim does not require the email claim to be present,
    however, we require it in our implementation - otherwise the user cannot be created.
    """

    sub: str

    email: EmailStr

    email_verified: bool | None = None
    name: str | None = None
    given_name: str | None = None
    family_name: str | None = None
    middle_name: str | None = None
    nickname: str | None = None
    preferred_username: str | None = None
    profile: AnyUrl | None = None
    picture: AnyUrl | None = None
    website: AnyUrl | None = None

    gender: str | None = None
    birthdate: str | None = None
    zoneinfo: str | None = None
    locale: str | None = None
    phone_number: str | None = None
    phone_number_verified: bool | None = None
    address: OIDCAddress | None = None
    updated_at: int | None = None
