import json
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from brickworks.common.env import settings

__all__ = ["InvalidToken", "decrypt_json", "encrypt_json"]


@lru_cache(maxsize=1)
def _get_fernet() -> MultiFernet:
    if not settings.CREDENTIAL_ENCRYPTION_KEYS:
        raise RuntimeError(
            "CREDENTIAL_ENCRYPTION_KEYS is not configured. "
            'Generate a key with: python -c "from cryptography.fernet import Fernet; '
            'print(Fernet.generate_key().decode())"'
        )
    return MultiFernet([Fernet(key.encode()) for key in settings.CREDENTIAL_ENCRYPTION_KEYS])


def encrypt_json(data: dict) -> bytes:
    """Encrypt a JSON-serializable dict with the current (first) encryption key."""
    return _get_fernet().encrypt(json.dumps(data).encode())


def decrypt_json(token: bytes) -> dict:
    """Decrypt a token produced by `encrypt_json`. Tries all configured keys, newest first."""
    decrypted: dict = json.loads(_get_fernet().decrypt(token))
    return decrypted
