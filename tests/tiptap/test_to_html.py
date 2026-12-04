from brickworks.tiptap.schema import (
    BoldMark,
    CodeMark,
    DocNode,
    HardBreakNode,
    HeadingAttrs,
    HeadingNode,
    ImageAttrs,
    ImageNode,
    LinkMark,
    LinkMarkAttrs,
    ParagraphNode,
    TableCellAttrs,
    TableCellNode,
    TableNode,
    TableRowNode,
    TextNode,
    UnderlineMark,
)
from brickworks.tiptap.to_html import render_tiptap_document_to_html, sanitize_html


def test_paragraph_renders_as_p_tag() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="hi")])])
    html = render_tiptap_document_to_html(doc)
    assert "<p>hi</p>" in html


def test_text_is_html_escaped() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="<script>alert(1)</script>")])])
    html = render_tiptap_document_to_html(doc)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_bold_mark_wraps_strong() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="b", marks=[BoldMark()])])])
    html = render_tiptap_document_to_html(doc)
    assert "<strong>b</strong>" in html


def test_heading_level_reflected_in_tag() -> None:
    doc = DocNode(content=[HeadingNode(attrs=HeadingAttrs(level=3), content=[TextNode(text="t")])])
    html = render_tiptap_document_to_html(doc)
    assert "<h3" in html and "</h3>" in html


def test_image_gets_email_compat_attrs() -> None:
    doc = DocNode(content=[ImageNode(attrs=ImageAttrs(src="https://x.com/i.png", alt="a", width=100, height=50))])
    html = render_tiptap_document_to_html(doc)
    assert 'width="100"' in html
    assert 'height="50"' in html
    assert 'border="0"' in html


def test_underline_mark_wraps_u() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="u", marks=[UnderlineMark()])])])
    html = render_tiptap_document_to_html(doc)
    assert "<u>u</u>" in html


def test_code_mark_wraps_code() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="c", marks=[CodeMark()])])])
    html = render_tiptap_document_to_html(doc)
    assert "<code" in html and ">c</code>" in html


def test_hard_break_renders_br() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="a"), HardBreakNode(), TextNode(text="b")])])
    html = render_tiptap_document_to_html(doc)
    assert "a<br>b" in html


def test_link_class_attr_rendered() -> None:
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
    html = render_tiptap_document_to_html(doc)
    assert 'class="text-primary"' in html


def test_merged_table_cell_style_sums_colwidth() -> None:
    doc = DocNode(
        content=[
            TableNode(
                content=[
                    TableRowNode(
                        content=[
                            TableCellNode(
                                attrs=TableCellAttrs(colspan=2, colwidth=[120, 80]),
                                content=[ParagraphNode(content=[])],
                            )
                        ]
                    )
                ]
            )
        ]
    )
    html = render_tiptap_document_to_html(doc)
    assert "width:200px" in html


def test_root_wrapper_matches_frontend_viewer_class() -> None:
    doc = DocNode(content=[])
    html = render_tiptap_document_to_html(doc)
    assert html == '<div class="tiptap-content"></div>'


def test_sanitize_html_strips_disallowed_tag() -> None:
    assert "<script>" not in sanitize_html("<script>alert(1)</script><p>ok</p>")


def test_sanitize_html_strips_disallowed_style_property() -> None:
    cleaned = sanitize_html('<p style="color:red;position:fixed">x</p>')
    assert "position" not in cleaned


def test_sanitize_html_strips_javascript_url() -> None:
    cleaned = sanitize_html('<a href="javascript:alert(1)">x</a>')
    assert "javascript:" not in cleaned


def test_sanitize_html_is_idempotent_on_own_output() -> None:
    doc = DocNode(content=[ParagraphNode(content=[TextNode(text="hi")])])
    html = render_tiptap_document_to_html(doc)
    assert sanitize_html(html) == html
