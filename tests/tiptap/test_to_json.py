from brickworks.tiptap.schema import DocNode, LinkMark, LinkMarkAttrs, ParagraphNode, TextNode
from brickworks.tiptap.to_json import serialize_tiptap_document, serialize_tiptap_document_str


def test_link_class_attr_serialized_by_alias() -> None:
    doc = DocNode(
        content=[
            ParagraphNode(
                content=[
                    TextNode(
                        text="link",
                        marks=[LinkMark(attrs=LinkMarkAttrs(href="https://x.com", class_="text-primary"))],
                    )
                ]
            )
        ]
    )
    data = serialize_tiptap_document(doc)
    assert data["content"][0]["content"][0]["marks"][0]["attrs"]["class"] == "text-primary"
    assert "class_" not in str(data)


def test_empty_marks_and_absent_optional_attrs_are_omitted() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="plain")])])
    data = serialize_tiptap_document(doc)
    text_node = data["content"][0]["content"][0]
    assert "marks" not in text_node


def test_serialize_str_is_valid_json_matching_dict_form() -> None:
    import json

    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="hi")])])
    assert json.loads(serialize_tiptap_document_str(doc)) == serialize_tiptap_document(doc)
