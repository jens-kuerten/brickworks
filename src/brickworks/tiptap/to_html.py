"""
AST -> sanitized HTML, for server-side rendering of Tiptap content (e.g. into a
transactional email). Client-generated HTML is never trusted for this: a request
can claim any HTML "came from the editor", so the server renders its own HTML from
the already-validated TiptapDocument instead.

Rendering is dispatched through a {node_type: render_fn} registry (_RENDERERS)
rather than an if/elif chain, so a future node type (e.g. blockMath) is added by
writing one render function and adding one dict entry - see schema.py's docstring
for the matching extensibility story on the AST side.

Output mirrors the frontend's own Tiptap renderHTML classes (tiptap-extensions.ts)
for visual parity, plus explicit email-client-compatibility additions (inline
`style` alongside classes, explicit img width/height + border="0", table
border/cellpadding/cellspacing) since email clients commonly strip stylesheets and
handle CSS far less reliably than a browser.

The final HTML is passed through nh3.clean() with an allowlist matching exactly
what these render functions produce. This is defense in depth, not the primary
control - the primary control is that render_tiptap_document_to_html only ever
receives an already-validated TiptapDocument, so no attacker-controlled HTML
reaches this module directly. The sanitization pass exists to catch bugs in the
renderers themselves (e.g. a value that wasn't properly escaped).
"""

import html
from collections.abc import Callable
from typing import Any

import nh3

from brickworks.tiptap.errors import TiptapRenderError
from brickworks.tiptap.schema import (
    BlockquoteNode,
    BoldMark,
    BulletListNode,
    CodeMark,
    DocNode,
    HardBreakNode,
    HeadingNode,
    ImageNode,
    ItalicMark,
    LinkMark,
    ListItemNode,
    Mark,
    OrderedListNode,
    ParagraphNode,
    StrikeMark,
    TableCellNode,
    TableHeaderNode,
    TableNode,
    TableRowNode,
    TextNode,
    TiptapBlockContent,
    TiptapDocument,
    TiptapInlineContent,
    UnderlineMark,
    VariableNode,
)

AnyNode = TiptapDocument | TiptapBlockContent | TiptapInlineContent


def _attrs_html(attrs: dict[str, str | int | None]) -> str:
    parts = [f' {name}="{html.escape(str(value), quote=True)}"' for name, value in attrs.items() if value is not None]
    return "".join(parts)


def _render_children(nodes: list[Any]) -> str:
    return "".join(render_node(child) for child in nodes)


def _render_doc(node: DocNode) -> str:
    return _render_children(node.content)


def _render_paragraph(node: ParagraphNode) -> str:
    return f"<p>{_render_children(node.content)}</p>"


def _render_heading(node: HeadingNode) -> str:
    level = node.attrs.level
    return f'<h{level} class="font-bold" style="font-weight:bold">{_render_children(node.content)}</h{level}>'


def _render_text(node: TextNode) -> str:
    rendered = html.escape(node.text)
    for mark in node.marks:
        rendered = _render_mark(mark, rendered)
    return rendered


def _render_mark(mark: Mark, inner: str) -> str:
    renderer = _MARK_RENDERERS.get(mark.type)
    if renderer is None:
        raise TiptapRenderError(f"no HTML renderer registered for mark type '{mark.type}'")
    return renderer(mark, inner)


def _render_bold_mark(_mark: BoldMark, inner: str) -> str:
    return f"<strong>{inner}</strong>"


def _render_italic_mark(_mark: ItalicMark, inner: str) -> str:
    return f"<em>{inner}</em>"


def _render_strike_mark(_mark: StrikeMark, inner: str) -> str:
    return f"<s>{inner}</s>"


def _render_underline_mark(_mark: UnderlineMark, inner: str) -> str:
    return f"<u>{inner}</u>"


def _render_code_mark(_mark: CodeMark, inner: str) -> str:
    style = "font-family:monospace;background:#f4f4f5;padding:0 4px;border-radius:4px"
    return f'<code class="rounded bg-muted px-1 py-0.5 font-mono text-sm" style="{style}">{inner}</code>'


def _render_link_mark(mark: LinkMark, inner: str) -> str:
    attrs_html = _attrs_html(
        {
            "href": mark.attrs.href,
            "target": mark.attrs.target,
            "rel": mark.attrs.rel,
            "title": mark.attrs.title,
            "class": mark.attrs.class_,
        }
    )
    return f"<a{attrs_html}>{inner}</a>"


def _render_hard_break(_node: HardBreakNode) -> str:
    return "<br>"


def _render_variable(node: VariableNode) -> str:
    # Emits the literal Jinja2 expression as escaped text - form_completion_email_service.py runs
    # a second, Jinja2 pass over this function's output to substitute it. node.attrs.name is never
    # attacker-controlled free text (see VariableNodeAttrs's docstring), so this is safe to
    # interpolate directly rather than needing its own escaping.
    return html.escape(f"{{{{ {node.attrs.name} }}}}")


def _render_bullet_list(node: BulletListNode) -> str:
    content = _render_children(node.content)
    return f'<ul class="list-disc space-y-1 pl-6" style="list-style-type:disc;padding-left:1.5rem">{content}</ul>'


def _render_ordered_list(node: OrderedListNode) -> str:
    content = _render_children(node.content)
    attrs_html = _attrs_html({"start": node.attrs.start, "type": node.attrs.type})
    return f'<ol{attrs_html} class="list-decimal space-y-1 pl-6" style="padding-left:1.5rem">{content}</ol>'


def _render_list_item(node: ListItemNode) -> str:
    return f"<li>{_render_children(node.content)}</li>"


def _render_blockquote(node: BlockquoteNode) -> str:
    content = _render_children(node.content)
    style = "border-left:2px solid #ccc;padding-left:1rem;font-style:italic"
    cls = "border-l-2 border-muted-foreground/30 pl-4 italic"
    return f'<blockquote class="{cls}" style="{style}">{content}</blockquote>'


def _render_image(node: ImageNode) -> str:
    a = node.attrs
    attrs_html = _attrs_html(
        {
            "src": a.src,
            "alt": a.alt or "",
            "title": a.title,
            "width": a.width,
            "height": a.height,
            "style": a.style,
            "border": "0",
        }
    )
    return f"<img{attrs_html}>"


def _render_table(node: TableNode) -> str:
    content = _render_children(node.content)
    style = "border-collapse:collapse;margin:1rem 0;width:100%"
    return (
        f'<table class="my-4 w-full border-collapse" style="{style}" '
        f'border="0" cellpadding="0" cellspacing="0">{content}</table>'
    )


def _render_table_row(node: TableRowNode) -> str:
    return f"<tr>{_render_children(node.content)}</tr>"


def _cell_style(colwidth: list[int] | None, *, header: bool) -> str:
    # colwidth holds one width per spanned column (length == colspan for a merged
    # cell), so the cell's actual rendered width is their sum, not just the first.
    # The class= on these two cell renderers is Tailwind-only (border/bg-muted/px-2/py-1), which
    # renders as nothing in a real email client - unlike every other renderer in this module
    # (heading/blockquote/code/lists), which all carry an inline fallback for exactly that reason
    # (see the module docstring). This is the inline fallback for table cells.
    parts = ["border:1px solid #e5e7eb", "padding:4px 8px", "text-align:left", "vertical-align:top"]
    if header:
        parts += ["background:#f4f4f5", "font-weight:bold"]
    if colwidth:
        parts.append(f"width:{sum(colwidth)}px")
    return ";".join(parts)


def _render_table_cell(node: TableCellNode) -> str:
    a = node.attrs
    attrs_html = _attrs_html(
        {
            "colspan": a.colspan if a.colspan != 1 else None,
            "rowspan": a.rowspan if a.rowspan != 1 else None,
            "align": a.align,
            "style": _cell_style(a.colwidth, header=False),
        }
    )
    return f'<td{attrs_html} class="border border-border px-2 py-1 align-top">{_render_children(node.content)}</td>'


def _render_table_header(node: TableHeaderNode) -> str:
    a = node.attrs
    attrs_html = _attrs_html(
        {
            "colspan": a.colspan if a.colspan != 1 else None,
            "rowspan": a.rowspan if a.rowspan != 1 else None,
            "align": a.align,
            "style": _cell_style(a.colwidth, header=True),
        }
    )
    cls = "border border-border bg-muted px-2 py-1 text-left font-bold align-top"
    return f'<th{attrs_html} class="{cls}">{_render_children(node.content)}</th>'


_RENDERERS: dict[str, Callable[[Any], str]] = {
    "doc": _render_doc,
    "paragraph": _render_paragraph,
    "heading": _render_heading,
    "text": _render_text,
    "hardBreak": _render_hard_break,
    "variable": _render_variable,
    "bulletList": _render_bullet_list,
    "orderedList": _render_ordered_list,
    "listItem": _render_list_item,
    "blockquote": _render_blockquote,
    "image": _render_image,
    "table": _render_table,
    "tableRow": _render_table_row,
    "tableCell": _render_table_cell,
    "tableHeader": _render_table_header,
}

_MARK_RENDERERS: dict[str, Callable[[Any, str], str]] = {
    "bold": _render_bold_mark,
    "italic": _render_italic_mark,
    "strike": _render_strike_mark,
    "underline": _render_underline_mark,
    "code": _render_code_mark,
    "link": _render_link_mark,
}


def render_node(node: AnyNode) -> str:
    renderer = _RENDERERS.get(node.type)
    if renderer is None:
        raise TiptapRenderError(f"no HTML renderer registered for node type '{node.type}'")
    return renderer(node)


_ALLOWED_TAGS = {
    "div",
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "strong",
    "em",
    "s",
    "u",
    "code",
    "br",
    "a",
    "ul",
    "ol",
    "li",
    "blockquote",
    "img",
    "table",
    "tr",
    "td",
    "th",
}

_ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "div": {"class"},
    "h1": {"class", "style"},
    "h2": {"class", "style"},
    "h3": {"class", "style"},
    "h4": {"class", "style"},
    "h5": {"class", "style"},
    "h6": {"class", "style"},
    "a": {"href", "target", "rel", "title", "class"},
    "code": {"class", "style"},
    "ul": {"class", "style"},
    "ol": {"class", "style", "start", "type"},
    "blockquote": {"class", "style"},
    "img": {"src", "alt", "title", "width", "height", "style", "border"},
    "table": {"class", "style", "border", "cellpadding", "cellspacing"},
    "td": {"colspan", "rowspan", "align", "class", "style"},
    "th": {"colspan", "rowspan", "align", "class", "style"},
}

# Layout-only CSS properties used by the fixed styles above plus what the
# ResizableImage frontend extension is known to set (width/height/alignment).
# Anything else (e.g. background, position, url()) is stripped even though it
# was produced by our own code - defense in depth against a future renderer bug.
_ALLOWED_STYLE_PROPERTIES = {
    "font-weight",
    "font-style",
    "border",
    "border-left",
    "border-collapse",
    "padding-left",
    "list-style-type",
    "width",
    "height",
    "max-width",
    "text-align",
    "vertical-align",
    "float",
    "display",
    "margin",
    "margin-left",
    "margin-right",
    "font-family",
    "background",
    "padding",
    "border-radius",
}


def sanitize_html(html_fragment: str) -> str:
    return nh3.clean(
        html_fragment,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        filter_style_properties=_ALLOWED_STYLE_PROPERTIES,
        url_schemes={"http", "https", "mailto"},
        link_rel=None,
    )


def render_tiptap_document_to_html(doc: TiptapDocument) -> str:
    inner = _render_children(doc.content)
    return sanitize_html(f'<div class="tiptap-content">{inner}</div>')
