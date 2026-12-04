import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from brickworks.core.env import settings

logger = logging.getLogger(__name__)


async def send_email(recipient_email: str, subject: str, body_plain: str, body_html: str) -> None:
    """
    Send an email using an SMTP server.
    """
    message = MIMEMultipart()
    message["From"] = settings.EMAIL_FROM
    message["To"] = recipient_email
    message["Subject"] = subject
    message.attach(MIMEText(body_plain, "plain"))
    message.attach(MIMEText(body_html, "html"))

    try:
        await aiosmtplib.send(
            message,
            hostname=settings.EMAIL_SMTP_SERVER,
            port=settings.EMAIL_SMTP_PORT,
            start_tls=settings.EMAIL_START_TLS,
            username=settings.EMAIL_USER,
            password=settings.EMAIL_PASSWORD,
        )
        logger.info(f"Email sent to {recipient_email} with subject '{subject}'")
    except Exception as e:
        logger.error(f"Failed to send email to {recipient_email}: {e}")
        raise
