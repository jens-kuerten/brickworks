import pytest

from brickworks.utils.crypto import InvalidToken, decrypt_json, encrypt_json


def test_encrypt_decrypt_round_trip() -> None:
    data = {"secret_key": "sk_test_123", "publishable_key": "pk_test_456"}
    token = encrypt_json(data)
    assert isinstance(token, bytes)
    assert decrypt_json(token) == data


def test_encrypted_value_does_not_contain_plaintext() -> None:
    token = encrypt_json({"secret_key": "sk_test_super_secret"})
    assert b"sk_test_super_secret" not in token


def test_tampered_ciphertext_raises() -> None:
    token = bytearray(encrypt_json({"secret_key": "sk_test_123"}))
    token[-1] ^= 0xFF  # flip bits near the end to corrupt the token
    with pytest.raises(InvalidToken):
        decrypt_json(bytes(token))
