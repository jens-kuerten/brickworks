from brickworks.email.transports.base_transport import EmailSender, EmailTransportBase, OutgoingEmail
from brickworks.email.transports.mailjet_transport import MailjetTransport
from brickworks.email.transports.smtp_transport import SmtpTransport

TRANSPORTS: dict[str, EmailTransportBase] = {
    "mailjet": MailjetTransport(),
    "smtp": SmtpTransport(),
}


def get_email_transport(name: str) -> EmailTransportBase:
    transport = TRANSPORTS.get(name)
    if not transport:
        raise ValueError(f"Email transport {name} not found!")
    return transport


__all__ = ["TRANSPORTS", "EmailSender", "EmailTransportBase", "OutgoingEmail", "get_email_transport"]
