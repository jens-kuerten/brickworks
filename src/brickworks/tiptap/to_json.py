import json

from pydantic import JsonValue

from brickworks.tiptap.schema import TiptapDocument


def _prune_empty_lists(value: JsonValue) -> JsonValue:
    # Mirrors ProseMirror's own Node.toJSON: `marks`/`content` are only included
    # when non-empty, an empty list is equivalent to the key being absent.
    if isinstance(value, dict):
        return {k: _prune_empty_lists(v) for k, v in value.items() if not (isinstance(v, list) and not v)}
    if isinstance(value, list):
        return [_prune_empty_lists(v) for v in value]
    return value


def serialize_tiptap_document(doc: TiptapDocument) -> dict:
    """AST -> Tiptap JSON dict. `by_alias=True` is required because LinkMarkAttrs.class_
    is aliased to the JSON key "class" (a Python keyword collision) - without it the
    output would contain the Python-only field name instead of what Tiptap expects.
    `exclude_none=True` plus pruning empty lists keeps output byte-for-byte close to
    what Tiptap's own serializer produces (absent optional attrs, no empty
    `marks`/`content` arrays)."""
    data = doc.model_dump(mode="json", by_alias=True, exclude_none=True)
    pruned = _prune_empty_lists(data)
    # model_dump() on a single model instance always yields a dict at the top level;
    # _prune_empty_lists is typed over the whole JsonValue union since it recurses
    # into lists/scalars too, so this just re-states that known top-level shape.
    assert isinstance(pruned, dict)
    return pruned


def serialize_tiptap_document_str(doc: TiptapDocument) -> str:
    return json.dumps(serialize_tiptap_document(doc))
