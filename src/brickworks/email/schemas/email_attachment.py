from dataclasses import dataclass, field


@dataclass
class EmailAttachment:
    """Represents an email attachment.

    Args:
        filename: The filename of the attachment (e.g. "report.pdf").
        content_type: MIME content type (e.g. "application/pdf", "image/png").
        data: Raw bytes of the attachment content.
        inline: When True the attachment is treated as an inline attachment
            (embedded in the HTML body).  Defaults to False.
        content_id: The Content-ID used to reference the attachment in HTML via
            ``cid:<content_id>``.  Required when *inline* is True.  If omitted
            and *inline* is True the value of *filename* is used as the
            Content-ID.
    """

    filename: str
    content_type: str
    data: bytes
    inline: bool = False
    content_id: str | None = field(default=None)

    def resolved_content_id(self) -> str:
        """Return the Content-ID to use, falling back to the filename."""
        return self.content_id if self.content_id is not None else self.filename
