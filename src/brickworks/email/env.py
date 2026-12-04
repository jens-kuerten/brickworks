from brickworks.core.env import BrickworksSettings


class BrickworksEmailSettings(BrickworksSettings):
    MAILJET_API_KEY: str = ""
    MAILJET_API_SECRET: str = ""  # nosec
    MAILJET_FROM_EMAIL: str = ""
    MAILJET_FROM_NAME: str = ""
    MAILJET_REPLY_TO_EMAIL: str = ""

    # Email settings
    EMAIL_SMTP_SERVER: str = ""  # e.g. smtp.gmail.com
    EMAIL_SMTP_PORT: int = 587
    EMAIL_SMTP_USER: str = ""
    EMAIL_SMTP_PASSWORD: str = ""  # nosec
    EMAIL_SMTP_FROM: str = ""
    EMAIL_SMTP_START_TLS: bool = True

    # Comma-separated recipients that may receive email; everything else is skipped (logged, not sent). An entry
    # starting with "@" allows a whole domain ("@example.com"), anything else is an exact address. Empty (the
    # default) means no restriction. For instances holding real data that must not reach real people: dev
    # databases restored from production, a migration rehearsal on a server.
    EMAIL_RECIPIENT_ALLOWLIST: str = ""


settings = BrickworksEmailSettings()
