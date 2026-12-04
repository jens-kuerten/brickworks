"""
Helpers for Tiptap documents containing `variable` nodes (see schema.py's VariableNode) that are
resolved on the backend rather than by the frontend.

form_completion_email_service.py resolves them with a Jinja2 pass over already-rendered HTML;
these helpers instead work on the stored JSON, for a caller that needs the *resolved document*
back (e.g. to show it in a read-only viewer) and not just HTML.
"""

from collections.abc import Mapping
from typing import Any


def substitute_variables(document: dict[str, Any], values: Mapping[str, str]) -> dict[str, Any]:
    """
    Return a copy of a Tiptap JSON document with every `variable` node replaced by a plain text node
    holding `values[name]`. A variable with no (or an empty) value is dropped rather than left
    behind: an unknown name must not leak a raw `{{ name }}` into user-facing text, and ProseMirror
    rejects empty text nodes, so an empty replacement can't be emitted either.
    """
    if not isinstance(document.get("content"), list):
        return dict(document)

    content: list[dict[str, Any]] = []
    for child in document["content"]:
        if child.get("type") == "variable":
            value = values.get(child.get("attrs", {}).get("name", ""))
            if value:
                content.append({"type": "text", "text": value})
        else:
            content.append(substitute_variables(child, values))
    return {**document, "content": content}


def has_text_content(document: dict[str, Any]) -> bool:
    """True if the document contains any non-blank text or any variable — i.e. an author actually wrote something."""
    if document.get("type") == "variable":
        return True
    if document.get("type") == "text":
        return bool(str(document.get("text", "")).strip())
    content = document.get("content")
    return isinstance(content, list) and any(has_text_content(child) for child in content)
