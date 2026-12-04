from brickworks.tiptap.from_json import parse_tiptap_json
from brickworks.tiptap.schema import DocNode
from brickworks.tiptap.to_json import serialize_tiptap_document


def test_default_confirmation_message_roundtrips_exactly(default_confirmation_message: dict) -> None:
    doc = parse_tiptap_json(default_confirmation_message)
    assert serialize_tiptap_document(doc) == default_confirmation_message


def test_kitchen_sink_roundtrips_exactly(kitchen_sink_doc: DocNode) -> None:
    data = serialize_tiptap_document(kitchen_sink_doc)
    reparsed = parse_tiptap_json(data)
    assert serialize_tiptap_document(reparsed) == data
