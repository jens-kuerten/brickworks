from typing import Any

from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from brickworks.utils.crypto import decrypt_json, encrypt_json


class EncryptedJSON(TypeDecorator[dict]):
    """
    A SQLAlchemy column type that transparently encrypts a JSON-serializable dict at rest,
    using the app-wide credential encryption key(s) (see `CREDENTIAL_ENCRYPTION_KEYS`).

    Intended for structured secrets (e.g. payment provider credentials) where different
    rows may have different fields, so a fixed set of encrypted columns doesn't fit.
    """

    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value: dict | None, dialect: Any) -> bytes | None:  # noqa: ANN401
        if value is None:
            return None
        return encrypt_json(value)

    def process_result_value(self, value: bytes | None, dialect: Any) -> dict | None:  # noqa: ANN401
        if value is None:
            return None
        return decrypt_json(value)
