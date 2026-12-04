import logging
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

import aiosmtplib
import html2text

from brickworks.email.exceptions import InvalidEmailCredentialsException, SendingEmailFailedException
from brickworks.email.transports.base_transport import EmailSender, EmailTransportBase, OutgoingEmail

logger = logging.getLogger(__name__)

DEFAULT_SMTP_PORT = 587


def _port(credentials: dict) -> int:
    return int(credentials.get("port") or DEFAULT_SMTP_PORT)


# "starttls": plain connection upgraded via STARTTLS (usually port 587). "tls": implicit TLS from the first byte
# (usually port 465) - STARTTLS against such a server just hangs. "none": plaintext (local test servers only).
TLS_MODES = ("starttls", "tls", "none")


def _tls_kwargs(credentials: dict) -> dict:
    mode = credentials.get("tls_mode") or "starttls"
    # start_tls=False explicitly: aiosmtplib's default (None) upgrades opportunistically whenever offered
    return {"use_tls": mode == "tls", "start_tls": mode == "starttls"}


class SmtpTransport(EmailTransportBase):
    """
    Credentials are all strings (connector credentials are a dict[str, str]): `port` defaults to 587 and
    `tls_mode` (see TLS_MODES) to "starttls".
    """

    name = "smtp"
    public_credential_fields = frozenset({"host", "port", "username", "tls_mode"})

    @classmethod
    def required_credential_fields(cls) -> set[str]:
        return {"host", "username", "password"}

    @classmethod
    def optional_credential_fields(cls) -> set[str]:
        return {"port", "tls_mode"}

    @classmethod
    def validate_credentials_shape(cls, credentials: dict) -> None:
        super().validate_credentials_shape(credentials)
        port = credentials.get("port")
        if port and (not str(port).isdigit() or not 0 < int(port) < 65536):
            raise ValueError(f"Invalid SMTP port: '{port}'")
        tls_mode = credentials.get("tls_mode")
        if tls_mode and tls_mode not in TLS_MODES:
            raise ValueError(f"tls_mode must be one of: {', '.join(TLS_MODES)}")

    async def send(self, credentials: dict, sender: EmailSender, email: OutgoingEmail) -> None:
        body_plain = email.body_plain or html2text.html2text(email.body_html)
        message = MIMEMultipart("related" if any(a.inline for a in email.attachments) else "mixed")
        message["From"] = formataddr((sender.name, sender.email)) if sender.name else sender.email
        message["To"] = email.recipient_email
        message["Subject"] = email.subject
        if sender.reply_to:
            message["Reply-To"] = sender.reply_to

        # Wrap the text parts in an alternative sub-part so clients can choose
        alternative = MIMEMultipart("alternative")
        alternative.attach(MIMEText(body_plain, "plain"))
        alternative.attach(MIMEText(email.body_html, "html"))
        message.attach(alternative)

        for att in email.attachments:
            main_type, sub_type = att.content_type.split("/", 1)
            mime_part = MIMEBase(main_type, sub_type)
            mime_part.set_payload(att.data)
            encoders.encode_base64(mime_part)
            if att.inline:
                mime_part.add_header("Content-Disposition", "inline", filename=att.filename)
                mime_part.add_header("Content-ID", f"<{att.resolved_content_id()}>")
            else:
                mime_part.add_header("Content-Disposition", "attachment", filename=att.filename)
            message.attach(mime_part)

        try:
            await aiosmtplib.send(
                message,
                hostname=credentials["host"],
                port=_port(credentials),
                **_tls_kwargs(credentials),
                username=credentials["username"],
                password=credentials["password"],
            )
            logger.info(f"Email sent to {email.recipient_email} with subject '{email.subject}'")
        except Exception as e:
            raise SendingEmailFailedException(
                f"Failed to send email to {email.recipient_email} with subject '{email.subject}' using SMTP. Error: {e}"
            ) from e

    async def verify(self, credentials: dict, sender: EmailSender) -> None:
        # Only proves the server accepts the login; whether it lets this account send as `sender.email` (e.g. a
        # Google Workspace alias) only shows on an actual send - that's what the connector's test email is for.
        smtp = aiosmtplib.SMTP(
            hostname=credentials["host"], port=_port(credentials), timeout=15, **_tls_kwargs(credentials)
        )
        try:
            await smtp.connect()
            await smtp.login(credentials["username"], credentials["password"])
        except aiosmtplib.SMTPAuthenticationError as exc:
            raise InvalidEmailCredentialsException("The SMTP server rejected the username or password.") from exc
        except (aiosmtplib.SMTPException, OSError) as exc:
            raise InvalidEmailCredentialsException(f"Could not connect to the SMTP server: {exc}") from exc
        finally:
            if smtp.is_connected:
                await smtp.quit()
