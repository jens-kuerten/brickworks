from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthSettings(BaseSettings):
    EMAIL_VERIFY_CODE_TTL_HOURS: int = 1
    PASSWORD_RESET_CODE_TTL_HOURS: int = 1
    FAMILY_INVITATION_TTL_DAYS: int = 7
    FAMILY_INVITATION_RESEND_COOLDOWN_MINUTES: int = 5

    # OIDC
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    REQUIRE_EMAIL_VALIDATION: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    USER_DEFAULT_LOCALE: str = "en"


settings = AuthSettings()
