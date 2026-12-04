import pytest

from brickworks.tiptap.errors import TiptapValidationError
from brickworks.tiptap.from_json import parse_tiptap_json


def test_parses_default_confirmation_message(default_confirmation_message: dict) -> None:
    doc = parse_tiptap_json(default_confirmation_message)
    assert doc.type == "doc"
    assert doc.content[0].type == "paragraph"


def test_parses_json_string() -> None:
    doc = parse_tiptap_json('{"type":"doc","content":[]}')
    assert doc.content == []


def test_unknown_node_type_raises_with_useful_message() -> None:
    with pytest.raises(TiptapValidationError, match="codeBlock"):
        parse_tiptap_json({"type": "doc", "content": [{"type": "codeBlock"}]})


def test_unknown_mark_type_raises() -> None:
    with pytest.raises(TiptapValidationError):
        parse_tiptap_json(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": "hi", "marks": [{"type": "highlight"}]}],
                    }
                ],
            }
        )


def test_unknown_attr_raises() -> None:
    with pytest.raises(TiptapValidationError):
        parse_tiptap_json({"type": "doc", "content": [{"type": "paragraph", "content": [], "attrs": {"foo": 1}}]})
