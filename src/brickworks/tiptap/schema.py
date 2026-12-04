"""
Python AST for a deliberate subset of the Tiptap document schema this backend
supports - not the full schema the frontend editor exposes.

The exact node/mark type names and attrs below are taken directly from the frontend's
Tiptap extension configuration (frontend/src/components/tiptap/tiptap-extensions.ts,
image-extension.ts). Documents produced by from_markdown.py / to_json.py are valid
input for the real Tiptap editor. The reverse is NOT true for every possible editor
document: StarterKit's codeBlock, horizontalRule, and (via separate extensions)
YouTube embeds and math are enabled in most editor instances but not modeled here -
parse_tiptap_json will reject a document that uses them. This is a deliberate v1
scope cut (see the module's plan/PR description), not an oversight; extend the
unions below before relying on this module to validate arbitrary stored rich-text
content that might use them. (Inline code IS modeled, via CodeMark - only the
codeBlock *node*, a separate StarterKit feature for multi-line code, is excluded.)

The one editor instance that's actually constrained to match this subset today is
the completion-email body (FormModel.completion_email_body): its Tiptap instance is
built with `emailSafe` (frontend/src/components/tiptap/tiptap.tsx), which swaps in
tiptap-extensions.ts's `emailSafeTiptapExtensions` and hides the math/YouTube toolbar
buttons, specifically so nothing an admin can type there ever fails to parse when
form_completion_email_service.py renders it. description/confirmation_message use
the unrestricted editor and aren't parsed server-side (yet), so they can freely
contain node types this module doesn't model.

Content is modeled per Tiptap's own content groups (block vs inline, plus a few
narrower per-node groups) as discriminated unions keyed by the node/mark "type"
field, rather than one flat "any node" union. This is what makes adding a new node
type later (e.g. a future math node) a localized change: add the model, add it to
the one union it belongs in, and every node whose content is typed against that
union alias picks it up automatically - see TiptapBlockContent / TiptapInlineContent.
"""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, field_validator

from brickworks.core.schemas.base_schema import BaseSchema


class TiptapASTModel(BaseSchema):
    """Base for every AST node/mark/attrs model. `extra="forbid"` makes an unknown
    attr on an otherwise-known node type a validation error too, not just an
    unknown `type` string."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Marks
# ---------------------------------------------------------------------------


class BoldMark(TiptapASTModel):
    type: Literal["bold"] = "bold"


class ItalicMark(TiptapASTModel):
    type: Literal["italic"] = "italic"


class StrikeMark(TiptapASTModel):
    type: Literal["strike"] = "strike"


class UnderlineMark(TiptapASTModel):
    type: Literal["underline"] = "underline"


class CodeMark(TiptapASTModel):
    type: Literal["code"] = "code"


class LinkMarkAttrs(TiptapASTModel):
    href: str
    target: str | None = None
    rel: str | None = None
    class_: str | None = Field(default=None, alias="class")
    title: str | None = None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class LinkMark(TiptapASTModel):
    type: Literal["link"] = "link"
    attrs: LinkMarkAttrs


Mark = Annotated[BoldMark | ItalicMark | StrikeMark | UnderlineMark | CodeMark | LinkMark, Field(discriminator="type")]


# ---------------------------------------------------------------------------
# Leaf / inline content
# ---------------------------------------------------------------------------


class TextNode(TiptapASTModel):
    type: Literal["text"] = "text"
    text: str
    marks: list[Mark] = []


class HardBreakNode(TiptapASTModel):
    type: Literal["hardBreak"] = "hardBreak"
    # No `content`/`attrs`: an inline atom, like Tiptap's own hardBreak node. It can
    # still carry marks (e.g. a break inside bold text), same as TextNode.
    marks: list[Mark] = []


class VariableNodeAttrs(TiptapASTModel):
    # One of a fixed, backend-known set (e.g. "contact.given_name") - never arbitrary user text,
    # since it's only ever produced by the frontend's variable-insert dropdown, not typed. See
    # to_html.py's _render_variable and form_completion_email_service.py for how this name is
    # turned into a Jinja2 expression and then resolved.
    name: str


class VariableNode(TiptapASTModel):
    type: Literal["variable"] = "variable"
    attrs: VariableNodeAttrs
    # No `content`: an inline atom, like image/hardBreak.


# Union type alias (not a hardcoded field type) so a future inline node, such as
# inlineMath, is added here as `TextNode | HardBreakNode | InlineMathNode` with no
# other change required anywhere that already types content as TiptapInlineContent.
TiptapInlineContent = Annotated[TextNode | HardBreakNode | VariableNode, Field(discriminator="type")]


# ---------------------------------------------------------------------------
# Block-capable node types
# ---------------------------------------------------------------------------


class ParagraphNode(TiptapASTModel):
    type: Literal["paragraph"] = "paragraph"
    content: list[TiptapInlineContent] = []


class HeadingAttrs(TiptapASTModel):
    level: Literal[1, 2, 3, 4, 5, 6]


class HeadingNode(TiptapASTModel):
    type: Literal["heading"] = "heading"
    attrs: HeadingAttrs
    content: list[TiptapInlineContent] = []


class ImageAttrs(TiptapASTModel):
    src: str
    alt: str | None = None
    title: str | None = None
    width: int | None = None
    height: int | None = None
    style: str | None = None


class ImageNode(TiptapASTModel):
    type: Literal["image"] = "image"
    attrs: ImageAttrs
    # No `content` field: image has no children in the Tiptap schema.


class ListItemNode(TiptapASTModel):
    type: Literal["listItem"] = "listItem"
    content: list["TiptapBlockContent"] = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def _first_child_is_paragraph(cls, v: list["TiptapBlockContent"]) -> list["TiptapBlockContent"]:
        if v[0].type != "paragraph":
            raise ValueError("listItem content must start with a paragraph")
        return v


class BulletListNode(TiptapASTModel):
    type: Literal["bulletList"] = "bulletList"
    content: list[ListItemNode] = Field(min_length=1)


class OrderedListAttrs(TiptapASTModel):
    start: int = 1
    type: str | None = None


class OrderedListNode(TiptapASTModel):
    type: Literal["orderedList"] = "orderedList"
    attrs: OrderedListAttrs = OrderedListAttrs()
    content: list[ListItemNode] = Field(min_length=1)


class BlockquoteNode(TiptapASTModel):
    type: Literal["blockquote"] = "blockquote"
    content: list["TiptapBlockContent"] = Field(min_length=1)


class TableCellAttrs(TiptapASTModel):
    colspan: int = 1
    rowspan: int = 1
    colwidth: list[int] | None = None
    align: Literal["left", "center", "right"] | None = None


class TableCellNode(TiptapASTModel):
    type: Literal["tableCell"] = "tableCell"
    attrs: TableCellAttrs = TableCellAttrs()
    content: list["TiptapBlockContent"] = Field(min_length=1)


class TableHeaderNode(TiptapASTModel):
    type: Literal["tableHeader"] = "tableHeader"
    attrs: TableCellAttrs = TableCellAttrs()
    content: list["TiptapBlockContent"] = Field(min_length=1)


TableRowContent = Annotated[TableCellNode | TableHeaderNode, Field(discriminator="type")]


class TableRowNode(TiptapASTModel):
    type: Literal["tableRow"] = "tableRow"
    content: list[TableRowContent] = Field(min_length=1)


class TableNode(TiptapASTModel):
    type: Literal["table"] = "table"
    content: list[TableRowNode] = Field(min_length=1)


# Union type alias for the general "block+" content group (doc / blockquote /
# tableCell / tableHeader content). A future block-group node, such as blockMath,
# is added here as one new `| BlockMathNode` member.
TiptapBlockContent = Annotated[
    ParagraphNode | HeadingNode | ImageNode | BulletListNode | OrderedListNode | BlockquoteNode | TableNode,
    Field(discriminator="type"),
]


class DocNode(TiptapASTModel):
    type: Literal["doc"] = "doc"
    content: list[TiptapBlockContent] = []


TiptapDocument = DocNode

for _model in (ListItemNode, BlockquoteNode, TableCellNode, TableHeaderNode):
    _model.model_rebuild()
