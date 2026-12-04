from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BrickworksSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


class Settings(BrickworksSettings):
    API_BASE_PATH: str = "/api/"

    # Database settings
    DB_HOST: str = "127.0.0.1:5432"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "postgres"
    DB_NAME: str = "postgres"
    # Postgres schema holding all tables (including alembic_version). Applied as the connection's
    # search_path; migrations create it if missing. Restricted to plain identifiers so it can be
    # interpolated safely into the search_path / CREATE SCHEMA statements.
    DB_SCHEMA: str = Field(default="public", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")

    # Email settings
    EMAIL_SMTP_SERVER: str = ""  # e.g. smtp.gmail.com
    EMAIL_SMTP_PORT: int = 587
    EMAIL_USER: str = ""
    EMAIL_PASSWORD: str = ""  # nosec
    EMAIL_FROM: str = ""
    EMAIL_START_TLS: bool = True

    DEBUG: bool = False
    # "json": structured single-line JSON (uvicorn + app logs unified), meant for
    # production log pipelines (e.g. Loki). "console": colorized, human-readable
    # output similar to uvicorn's own default logging, without timestamp/tenant
    # context that's redundant when running locally. Defaults to "json" so a
    # misconfigured deployment fails safe toward the structured format.
    LOG_FORMAT: Literal["json", "console"] = "json"
    # Scheme used when building tenant-facing links (verification/reset/magic-login emails,
    # this CLI). Flip to False for local dev instances that aren't served over TLS.
    USE_HTTPS: bool = True


settings = Settings()
