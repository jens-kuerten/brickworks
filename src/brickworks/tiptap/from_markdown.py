"""
Markdown -> AST, for the AI-writes-content path (an AI naturally produces markdown;
this turns it into a TiptapDocument that to_json.py can then serialize into a field
like FormModel.confirmation_message).

Uses markdown-it-py's token stream, converted to a real tree via
markdown_it.tree.SyntaxTreeNode, and walked recursively - one _convert_x function
per markdown-it node type, dispatched by node.type, the same "independent branch
per type" shape as to_html.py's render registry.

Two schema mismatches between markdown and Tiptap are handled explicitly rather
than silently:
- Tiptap's `image` node is block-group (per image-extension.ts), but markdown's
  `![alt](src)` is an inline token. An image alone in its own paragraph becomes a
  standalone ImageNode; an image interleaved with text splits the paragraph around
  it (see _convert_paragraph_content). An image nested inside a mark (e.g. a linked
  image) or inside a heading/table cell is not supported and raises.
- Any markdown construct with no mapping here (fenced code, `hr`, an image nested
  in an unsupported position, etc.) raises TiptapValidationError rather than being
  dropped - consistent with from_json.py's fail-loud policy, for the same reason:
  an AI-authored document that silently lost content is a correctness bug, not a
  cosmetic one.
"""

from typing import Literal

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from pydantic import ValidationError

from brickworks.tiptap.errors import TiptapValidationError
from brickworks.tiptap.schema import (
    BlockquoteNode,
    BoldMark,
    BulletListNode,
    CodeMark,
    HardBreakNode,
    HeadingAttrs,
    HeadingNode,
    ImageAttrs,
    ImageNode,
    ItalicMark,
    LinkMark,
    LinkMarkAttrs,
    ListItemNode,
    Mark,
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
    TiptapBlockContent,
    TiptapDocument,
    TiptapInlineContent,
)

# "gfm-like" enables markdown-it's table + strikethrough core rules on top of
# commonmark (needed for the `table` node and the `strike` mark); linkify (turning
# bare URLs into links automatically) is disabled to keep conversion deterministic -
# an explicit [text](url) is required, matching the v1 mark/node list.
_MD = MarkdownIt("gfm-like").disable("linkify")

# markdown-it-py types a SyntaxTreeNode's own attrs as str | int | float; ATX/setext
# headings are always h1-h6, so a lookup (rather than int(node.tag[1:])) both narrows
# to Tiptap's Literal[1..6] level and fails loudly on an unexpected tag.
_HEADING_LEVELS: dict[str, Literal[1, 2, 3, 4, 5, 6]] = {f"h{i}": i for i in (1, 2, 3, 4, 5, 6)}


def _attr_str(node: SyntaxTreeNode, key: str) -> str | None:
    value = node.attrs.get(key)
    return value if isinstance(value, str) else None


def parse_markdown(text: str) -> TiptapDocument:
    tree = SyntaxTreeNode(_MD.parse(text))
    try:
        return TiptapDocument(content=_convert_block_children(tree.children))
    except ValidationError as exc:
        raise TiptapValidationError.from_pydantic(exc) from exc


def _convert_block_children(nodes: list[SyntaxTreeNode]) -> list[TiptapBlockContent]:
    result: list[TiptapBlockContent] = []
    for node in nodes:
        converted = _convert_block(node)
        if isinstance(converted, list):
            result.extend(converted)
        else:
            result.append(converted)
    return result


def _convert_block(node: SyntaxTreeNode) -> TiptapBlockContent | list[TiptapBlockContent]:
    if node.type == "paragraph":
        return _convert_paragraph_content(node.children[0])
    if node.type == "heading":
        level = _HEADING_LEVELS.get(node.tag or "")
        if level is None:
            raise TiptapValidationError(f"unsupported heading tag '{node.tag}'")
        return HeadingNode(attrs=HeadingAttrs(level=level), content=_convert_inline_strict(node.children[0]))
    if node.type == "bullet_list":
        return BulletListNode(content=[_convert_list_item(c) for c in node.children])
    if node.type == "ordered_list":
        start = node.attrs.get("start", 1)
        return OrderedListNode(
            attrs=OrderedListAttrs(start=start), content=[_convert_list_item(c) for c in node.children]
        )
    if node.type == "blockquote":
        return BlockquoteNode(content=_convert_block_children(node.children))
    if node.type == "table":
        return _convert_table(node)
    raise TiptapValidationError(f"unsupported markdown block construct '{node.type}'")


def _convert_list_item(node: SyntaxTreeNode) -> ListItemNode:
    content = _convert_block_children(node.children)
    if not content or content[0].type != "paragraph":
        # Tiptap's listItem schema requires content to start with a paragraph
        # (content: "paragraph block*"); normalize with an empty leading paragraph
        # rather than reject, e.g. for `- ![alt](src)` (an item that's only an image).
        content = [ParagraphNode(content=[]), *content]
    return ListItemNode(content=content)


def _convert_table(node: SyntaxTreeNode) -> TableNode:
    rows: list[TableRowNode] = []
    for section in node.children:  # thead, tbody
        for tr in section.children:
            rows.append(TableRowNode(content=[_convert_table_cell(cell) for cell in tr.children]))
    return TableNode(content=rows)


def _convert_table_cell(cell: SyntaxTreeNode) -> TableCellNode | TableHeaderNode:
    inline = cell.children[0] if cell.children else None
    content = [ParagraphNode(content=_convert_inline_strict(inline) if inline is not None else [])]
    attrs = TableCellAttrs(align=_parse_text_align(_attr_str(cell, "style")))
    if cell.type == "th":
        return TableHeaderNode(attrs=attrs, content=content)
    return TableCellNode(attrs=attrs, content=content)


def _parse_text_align(style: str | None) -> Literal["left", "center", "right"] | None:
    # markdown-it encodes column alignment as a `style="text-align:<value>"` attr.
    if not style:
        return None
    value = style.split(":", 1)[-1].strip()
    if value == "left":
        return "left"
    if value == "center":
        return "center"
    if value == "right":
        return "right"
    return None


def _convert_paragraph_content(inline_node: SyntaxTreeNode) -> list[TiptapBlockContent]:
    """Convert a paragraph's `inline` child into one or more blocks, splitting
    around any top-level image (see module docstring)."""
    blocks: list[TiptapBlockContent] = []
    run: list[SyntaxTreeNode] = []

    def flush_run() -> None:
        if run:
            blocks.append(ParagraphNode(content=_convert_inline_run(run, [])))
            run.clear()

    for child in inline_node.children:
        if child.type == "image":
            flush_run()
            blocks.append(_convert_image(child))
        else:
            run.append(child)
    flush_run()
    return blocks or [ParagraphNode(content=[])]


def _convert_inline_strict(inline_node: SyntaxTreeNode) -> list[TiptapInlineContent]:
    """Convert an `inline` node's children with no image promotion allowed - used
    for headings and table cells, where Tiptap's schema has no room for a
    block-group image node."""
    return _convert_inline_run(inline_node.children, [])


def _convert_inline_run(nodes: list[SyntaxTreeNode], active_marks: list[Mark]) -> list[TiptapInlineContent]:
    result: list[TiptapInlineContent] = []
    for node in nodes:
        if node.type == "text":
            # markdown-it sometimes emits a trailing empty text token at the end of
            # an inline sequence; ProseMirror's schema disallows empty text nodes,
            # so an empty one would fail to load in the real Tiptap editor.
            if node.content:
                result.append(_text_node(node.content, active_marks))
        elif node.type == "code_inline":
            result.append(_text_node(node.content, [*active_marks, CodeMark()]))
        elif node.type == "softbreak":
            result.append(_text_node(" ", active_marks))
        elif node.type == "hardbreak":
            # A real forced line break, not a literal "\n" character - a raw
            # newline inside a text node has no meaning in HTML/ProseMirror and
            # would just collapse to whitespace, silently losing the break.
            result.append(HardBreakNode(marks=list(active_marks)))
        elif node.type == "strong":
            result.extend(_convert_inline_run(node.children, [*active_marks, BoldMark()]))
        elif node.type == "em":
            result.extend(_convert_inline_run(node.children, [*active_marks, ItalicMark()]))
        elif node.type == "s":
            result.extend(_convert_inline_run(node.children, [*active_marks, StrikeMark()]))
        elif node.type == "link":
            href = _attr_str(node, "href")
            if href is None:
                raise TiptapValidationError("markdown 'link' token is missing its href")
            link_mark = LinkMark(attrs=LinkMarkAttrs(href=href, title=_attr_str(node, "title")))
            result.extend(_convert_inline_run(node.children, [*active_marks, link_mark]))
        else:
            raise TiptapValidationError(
                f"unsupported markdown inline construct '{node.type}' "
                "(images are only supported as their own paragraph or interleaved with plain "
                "paragraph text - not inside marks, headings, or table cells)"
            )
    return result


def _text_node(text: str, marks: list[Mark]) -> TiptapInlineContent:
    return TextNode(text=text, marks=list(marks))


def _convert_image(node: SyntaxTreeNode) -> ImageNode:
    # markdown-it always leaves attrs["alt"] empty for `image` tokens - the real
    # alt text ends up in node.content (built from the image's own text children).
    return ImageNode(
        attrs=ImageAttrs(
            src=_attr_str(node, "src") or "",
            alt=node.content or None,
            title=_attr_str(node, "title"),
        )
    )
