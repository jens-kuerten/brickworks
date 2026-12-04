import pytest
from pydantic import ValidationError

from brickworks.tiptap.schema import (
    BulletListNode,
    DocNode,
    HeadingAttrs,
    ListItemNode,
    ParagraphNode,
    TextNode,
)


def test_unknown_attr_on_known_node_rejected() -> None:
    with pytest.raises(ValidationError):
        ParagraphNode.model_validate({"type": "paragraph", "content": [], "attrs": {"foo": "bar"}})


def test_unknown_node_type_rejected() -> None:
    with pytest.raises(ValidationError):
        DocNode.model_validate({"type": "doc", "content": [{"type": "codeBlock"}]})


def test_heading_level_out_of_range_rejected() -> None:
    with pytest.raises(ValidationError):
        # model_validate (not the constructor) so the out-of-range value isn't a
        # static Literal[7] the type checker would flag before this ever runs -
        # this is exactly how real (untrusted) input reaches the schema anyway.
        HeadingAttrs.model_validate({"level": 7})


def test_bullet_list_requires_at_least_one_item() -> None:
    with pytest.raises(ValidationError):
        BulletListNode(content=[])


def test_list_item_must_start_with_paragraph() -> None:
    with pytest.raises(ValidationError):
        ListItemNode.model_validate(
            {"type": "listItem", "content": [{"type": "image", "attrs": {"src": "https://x.com/i.png"}}]}
        )


def test_list_item_starting_with_paragraph_is_valid() -> None:
    item = ListItemNode(content=[ParagraphNode(content=[TextNode(text="ok")])])
    assert item.content[0].type == "paragraph"
