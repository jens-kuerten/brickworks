from brickworks.tiptap.from_markdown import parse_markdown
from brickworks.tiptap.to_html import render_tiptap_document_to_html


def test_invite_style_markdown_renders_to_html() -> None:
    text = (
        "# You're invited!\n\n"
        "Hi there, thanks for signing up. Here is your **personal invite link**:\n\n"
        "[Join the session](https://example.com/invite/abc123)\n\n"
        "See you there!\n"
    )
    html = render_tiptap_document_to_html(parse_markdown(text))
    assert "<h1" in html
    assert "<strong>personal invite link</strong>" in html
    assert '<a href="https://example.com/invite/abc123"' in html


def test_table_and_image_markdown_renders_to_html() -> None:
    text = "| Name | Role |\n|---|---|\n| Ada | Engineer |\n\n![logo](https://example.com/logo.png)\n"
    html = render_tiptap_document_to_html(parse_markdown(text))
    assert "<table" in html
    assert "<th" in html and "Name" in html
    assert '<img src="https://example.com/logo.png"' in html
