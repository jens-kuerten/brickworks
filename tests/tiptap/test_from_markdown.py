import pytest

from brickworks.tiptap.errors import TiptapValidationError
from brickworks.tiptap.from_markdown import parse_markdown
from brickworks.tiptap.schema import (
    BlockquoteNode,
    BulletListNode,
    HeadingNode,
    ImageNode,
    LinkMark,
    ListItemNode,
    OrderedListNode,
    ParagraphNode,
    TableHeaderNode,
    TableNode,
    TextNode,
)


def test_bold_italic_strike_marks() -> None:
    doc = parse_markdown("**bold** *italic* ~~strike~~\n")
    para = doc.content[0]
    assert isinstance(para, ParagraphNode)
    marks_by_text: dict[str, list[str]] = {}
    for n in para.content:
        assert isinstance(n, TextNode)
        marks_by_text[n.text] = [m.type for m in n.marks]
    assert marks_by_text["bold"] == ["bold"]
    assert marks_by_text["italic"] == ["italic"]
    assert marks_by_text["strike"] == ["strike"]


@pytest.mark.parametrize("level", [1, 2, 3, 4, 5, 6])
def test_heading_levels(level: int) -> None:
    doc = parse_markdown(f"{'#' * level} Title\n")
    heading = doc.content[0]
    assert isinstance(heading, HeadingNode)
    assert heading.attrs.level == level
    text_node = heading.content[0]
    assert isinstance(text_node, TextNode)
    assert text_node.text == "Title"


def test_link_with_title() -> None:
    doc = parse_markdown('[text](https://example.com "a title")\n')
    para = doc.content[0]
    assert isinstance(para, ParagraphNode)
    text_node = para.content[0]
    assert isinstance(text_node, TextNode)
    link_mark = text_node.marks[0]
    assert isinstance(link_mark, LinkMark)
    assert link_mark.attrs.href == "https://example.com"
    assert link_mark.attrs.title == "a title"


def test_nested_lists_and_ordered_start() -> None:
    doc = parse_markdown("5. fifth\n6. sixth\n")
    ordered = doc.content[0]
    assert isinstance(ordered, OrderedListNode)
    assert ordered.attrs.start == 5
    assert len(ordered.content) == 2
    assert ordered.content[0].content[0].type == "paragraph"


def test_blockquote() -> None:
    doc = parse_markdown("> quoted text\n")
    quote = doc.content[0]
    assert isinstance(quote, BlockquoteNode)
    para = quote.content[0]
    assert isinstance(para, ParagraphNode)
    text_node = para.content[0]
    assert isinstance(text_node, TextNode)
    assert text_node.text == "quoted text"


def test_standalone_image_becomes_block_node() -> None:
    doc = parse_markdown("![alt text](https://example.com/img.png)\n")
    assert len(doc.content) == 1
    image = doc.content[0]
    assert isinstance(image, ImageNode)
    assert image.attrs.src == "https://example.com/img.png"
    assert image.attrs.alt == "alt text"


def test_inline_image_splits_surrounding_paragraph() -> None:
    doc = parse_markdown("before ![alt](https://example.com/i.png) after\n")
    types = [n.type for n in doc.content]
    assert types == ["paragraph", "image", "paragraph"]
    before, _image, after = doc.content
    assert isinstance(before, ParagraphNode)
    assert isinstance(after, ParagraphNode)
    before_text, after_text = before.content[0], after.content[0]
    assert isinstance(before_text, TextNode)
    assert isinstance(after_text, TextNode)
    assert before_text.text == "before "
    assert after_text.text == " after"


def test_table_with_alignment() -> None:
    doc = parse_markdown("| A | B |\n|:--|--:|\n| 1 | 2 |\n")
    table = doc.content[0]
    assert isinstance(table, TableNode)
    header_row, data_row = table.content
    assert [c.type for c in header_row.content] == ["tableHeader", "tableHeader"]
    left_header, right_header = header_row.content
    assert isinstance(left_header, TableHeaderNode)
    assert isinstance(right_header, TableHeaderNode)
    assert left_header.attrs.align == "left"
    assert right_header.attrs.align == "right"
    assert [c.type for c in data_row.content] == ["tableCell", "tableCell"]


def test_list_item_that_is_only_an_image_gets_leading_empty_paragraph() -> None:
    doc = parse_markdown("- ![alt](https://x.com/i.png)\n")
    bullet_list = doc.content[0]
    assert isinstance(bullet_list, BulletListNode)
    item = bullet_list.content[0]
    assert isinstance(item, ListItemNode)
    leading, image = item.content
    assert isinstance(leading, ParagraphNode)
    assert leading.content == []
    assert isinstance(image, ImageNode)


def test_inline_code_mark() -> None:
    doc = parse_markdown("some `inline code` here\n")
    para = doc.content[0]
    assert isinstance(para, ParagraphNode)
    code_node = next(n for n in para.content if isinstance(n, TextNode) and n.text == "inline code")
    assert isinstance(code_node, TextNode)
    assert [m.type for m in code_node.marks] == ["code"]


def test_hard_break_becomes_real_node_not_literal_newline() -> None:
    doc = parse_markdown("line one  \nline two\n")
    para = doc.content[0]
    assert isinstance(para, ParagraphNode)
    types = [n.type for n in para.content]
    assert types == ["text", "hardBreak", "text"]
    for n in para.content:
        assert not (isinstance(n, TextNode) and "\n" in n.text)


def test_fenced_code_block_raises() -> None:
    with pytest.raises(TiptapValidationError):
        parse_markdown("```\nprint(1)\n```\n")


def test_no_trailing_empty_text_nodes() -> None:
    doc = parse_markdown("word **bold**\n")
    para = doc.content[0]
    assert isinstance(para, ParagraphNode)
    for n in para.content:
        assert not (isinstance(n, TextNode) and n.text == "")
