from pydantic import ValidationError

from brickworks.tiptap.errors import TiptapValidationError
from brickworks.tiptap.schema import TiptapDocument


def parse_tiptap_json(data: str | dict) -> TiptapDocument:
    """Parse Tiptap JSON (as stored e.g. in FormModel.confirmation_message, or an
    already-decoded dict) into a validated TiptapDocument.

    Fails loudly (TiptapValidationError) on any node/mark type or attr outside the
    supported schema, rather than silently dropping unrecognized content - an
    AI-authored document that silently lost content, or a confirmation message that
    silently dropped part of the author's text, is worse than a clear error at
    conversion time.
    """
    try:
        if isinstance(data, str):
            return TiptapDocument.model_validate_json(data)
        return TiptapDocument.model_validate(data)
    except ValidationError as exc:
        raise TiptapValidationError.from_pydantic(exc) from exc
