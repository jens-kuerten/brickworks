from pydantic_settings import BaseSettings, SettingsConfigDict


class CommonSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    SESSION_DURATION_DAYS: int = 7
    SESSION_TTL_MINUTES: int = 10
    SESSION_COOKIE_SECRET: str = "your-secure-session-secret"

    REFRESH_TOKEN_GRACE_PERIOD_SECONDS: int = 10  # Grace period for using previous refresh token

    JWT_SECRET: str = "your-secure-jwt-secret"

    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    S3_HOST: str = "localhost"
    S3_TLS: bool = True
    S3_BUCKET: str = "brickworks-files"
    S3_PUBLIC_KEY_PREFIX: str = "public-"
    S3_PUBLIC_BUCKET_URL: str = ""  # empty = private bucket: files are served through presigned download URLs
    S3_DOWNLOAD_URL_EXPIRY_SECONDS: int = 3600  # validity of the download_url in file responses

    SUPERADMINS: list[str] = []  # List of emails that automatically get superadmin rights on user creation
    # lists need to be formatted as JSON arrays in the .env file, e.g. '["email@example.com"]'

    # Fernet keys for encrypting secrets stored in the database. The first key is used for encryption;
    # the rest are tried for decryption only, to support key rotation. MUST be overridden in production.
    # Formatted as a JSON array in the .env file, e.g. '["<generated-fernet-key>"]'.
    # Generate a key with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    CREDENTIAL_ENCRYPTION_KEYS: list[str] = ["_tDNaISqlymauaMno1vpuvsMdIOXxXVKJZTMCunLcQo="]

    USER_DEFAULT_TIMEZONE: str = (
        "Europe/Belgrade"  # Default timezone for users, used when no timezone is set for a user
    )


settings = CommonSettings()
