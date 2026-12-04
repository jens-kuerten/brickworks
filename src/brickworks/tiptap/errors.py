from pydantic import ValidationError


class TiptapValidationError(ValueError):
    """Raised when input (Tiptap JSON or markdown) can't be converted into a valid
    TiptapDocument. Wraps the underlying cause so callers don't need to import
    pydantic just to catch a parse failure."""

    @classmethod
    def from_pydantic(cls, exc: ValidationError) -> "TiptapValidationError":
        details = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors())
        error = cls(f"invalid Tiptap document: {details}")
        error.__cause__ = exc
        return error


class TiptapRenderError(ValueError):
    """Raised when a TiptapDocument (or a node within it) has no registered HTML
    renderer."""
