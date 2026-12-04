import json

import pytest

from app.crm.routes.public_form_router import _DEFAULT_CONFIRMATION_MESSAGE
from brickworks.tiptap.schema import (
    BlockquoteNode,
    BoldMark,
    BulletListNode,
    DocNode,
    HeadingAttrs,
    HeadingNode,
    ImageAttrs,
    ImageNode,
    ItalicMark,
    LinkMark,
    LinkMarkAttrs,
    ListItemNode,
    OrderedListAttrs,
    OrderedListNode,
    ParagraphNode,
    StrikeMark,
    TableCellAttrs,
    TableCellNode,
    TableHeaderNode,
    TableNode,
    TableRowNode,
    TextNode,
)


@pytest.fixture
def default_confirmation_message() -> dict:
    """The real fallback confirmation message from public_form_router.py, imported
    directly so this fixture can never drift from the real default."""
    return json.loads(_DEFAULT_CONFIRMATION_MESSAGE)


@pytest.fixture
def kitchen_sink_doc() -> DocNode:
    """A hand-built TiptapDocument exercising every v1 node/mark type, nested at
    least two levels deep (blockquote > bulletList > listItem > table)."""
    return DocNode(
        content=[
            HeadingNode(attrs=HeadingAttrs(level=2), content=[TextNode(text="Kitchen sink")]),
            ParagraphNode(
                content=[
                    TextNode(text="plain "),
                    TextNode(text="bold", marks=[BoldMark()]),
                    TextNode(text=" "),
                    TextNode(text="italic", marks=[ItalicMark()]),
                    TextNode(text=" "),
                    TextNode(text="strike", marks=[StrikeMark()]),
                    TextNode(text=" "),
                    TextNode(
                        text="link",
                        marks=[LinkMark(attrs=LinkMarkAttrs(href="https://example.com", title="t"))],
                    ),
                ]
            ),
            ImageNode(attrs=ImageAttrs(src="https://example.com/img.png", alt="alt", width=100, height=50)),
            BlockquoteNode(
                content=[
                    BulletListNode(
                        content=[
                            ListItemNode(
                                content=[
                                    ParagraphNode(content=[TextNode(text="nested item")]),
                                    TableNode(
                                        content=[
                                            TableRowNode(
                                                content=[
                                                    TableHeaderNode(
                                                        attrs=TableCellAttrs(align="left"),
                                                        content=[ParagraphNode(content=[TextNode(text="H")])],
                                                    )
                                                ]
                                            ),
                                            TableRowNode(
                                                content=[
                                                    TableCellNode(
                                                        attrs=TableCellAttrs(align="center"),
                                                        content=[ParagraphNode(content=[TextNode(text="D")])],
                                                    )
                                                ]
                                            ),
                                        ]
                                    ),
                                ]
                            )
                        ]
                    )
                ]
            ),
            OrderedListNode(
                attrs=OrderedListAttrs(start=3),
                content=[ListItemNode(content=[ParagraphNode(content=[TextNode(text="third")])])],
            ),
        ]
    )
