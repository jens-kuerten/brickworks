from brickworks.core.models.encrypted_type import EncryptedJSON

_TYPE = EncryptedJSON()


def test_process_bind_and_result_round_trip() -> None:
    data = {"secret_key": "sk_test_123"}
    bound = _TYPE.process_bind_param(data, dialect=None)
    assert isinstance(bound, bytes)
    assert _TYPE.process_result_value(bound, dialect=None) == data


def test_none_passes_through_unchanged() -> None:
    assert _TYPE.process_bind_param(None, dialect=None) is None
    assert _TYPE.process_result_value(None, dialect=None) is None


def test_bound_value_does_not_contain_plaintext() -> None:
    bound = _TYPE.process_bind_param({"secret_key": "sk_test_should_not_leak"}, dialect=None)
    assert bound is not None
    assert b"sk_test_should_not_leak" not in bound
