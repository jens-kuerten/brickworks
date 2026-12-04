import base64
import logging

from aiohttp import BasicAuth, ClientError, ClientSession, ClientTimeout
from pydantic import BaseModel, EmailStr

from brickworks.email.exceptions import InvalidEmailCredentialsException, SendingEmailFailedException
from brickworks.email.transports.base_transport import EmailSender, EmailTransportBase, OutgoingEmail

logger = logging.getLogger(__name__)

SEND_ENDPOINT = "https://api.mailjet.com/v3.1/send"
SENDER_ENDPOINT = "https://api.mailjet.com/v3/REST/sender"
# aiohttp's default is 5 minutes - far too long for a request handler (verify) or a cron sending a batch (send)
SEND_TIMEOUT = ClientTimeout(total=30)
VERIFY_TIMEOUT = ClientTimeout(total=15)


class InlinedAttachmentsSchema(BaseModel):
    ContentType: str
    Filename: str
    Base64Content: str
    ContentID: str | None = None


class AttachmentsSchema(BaseModel):
    ContentType: str
    Filename: str
    Base64Content: str


class MailjetMessage(BaseModel):
    class EmailName(BaseModel):
        Email: EmailStr
        Name: str | None = None

    From: EmailName
    To: list[EmailName]
    ReplyTo: EmailName | None = None
    TextPart: str | None = None
    HtmlPart: str | None = None
    Subject: str
    InlinedAttachments: list[InlinedAttachmentsSchema] | None = None
    Attachments: list[AttachmentsSchema] | None = None
    TrackOpens: str = "disabled"
    TrackClicks: str = "disabled"


class MailjetPayload(BaseModel):
    Messages: list[MailjetMessage]


def _auth(credentials: dict) -> BasicAuth:
    return BasicAuth(credentials["api_key"], credentials["api_secret"])


def sender_is_validated(senders: list[dict], from_email: str) -> bool:
    """
    Mailjet only sends from addresses validated on the account: either the exact address, or a whole domain, which
    its sender list represents as "*@example.com". Only "Active" senders may send.
    """
    email = from_email.strip().lower()
    domain_wildcard = "*@" + email.rpartition("@")[2]
    return any(
        s.get("Status") == "Active" and str(s.get("Email", "")).lower() in (email, domain_wildcard) for s in senders
    )


class MailjetTransport(EmailTransportBase):
    name = "mailjet"

    @classmethod
    def required_credential_fields(cls) -> set[str]:
        return {"api_key", "api_secret"}

    async def send(self, credentials: dict, sender: EmailSender, email: OutgoingEmail) -> None:
        inlined: list[InlinedAttachmentsSchema] = []
        regular: list[AttachmentsSchema] = []
        for att in email.attachments:
            b64 = base64.b64encode(att.data).decode()
            if att.inline:
                inlined.append(
                    InlinedAttachmentsSchema(
                        ContentType=att.content_type,
                        Filename=att.filename,
                        Base64Content=b64,
                        ContentID=att.resolved_content_id(),
                    )
                )
            else:
                regular.append(
                    AttachmentsSchema(
                        ContentType=att.content_type,
                        Filename=att.filename,
                        Base64Content=b64,
                    )
                )
        message = MailjetMessage(
            From=MailjetMessage.EmailName(Email=sender.email, Name=sender.name),
            To=[MailjetMessage.EmailName(Email=email.recipient_email)],
            HtmlPart=email.body_html,
            Subject=email.subject,
            ReplyTo=MailjetMessage.EmailName(Email=sender.reply_to, Name=sender.name) if sender.reply_to else None,
            InlinedAttachments=inlined or None,
            Attachments=regular or None,
        )
        payload = MailjetPayload(Messages=[message])

        try:
            async with (
                ClientSession(timeout=SEND_TIMEOUT) as session,
                session.post(SEND_ENDPOINT, json=payload.model_dump(), auth=_auth(credentials)) as response,
            ):
                if response.status != 200:
                    text = await response.text()
                    raise SendingEmailFailedException(
                        f"Mailjet API returned status code {response.status} for email to {email.recipient_email} "
                        f"with subject: {email.subject}. Response: {text}"
                    )
                response_json = await response.json()
        except (ClientError, TimeoutError, ValueError) as exc:
            raise SendingEmailFailedException(
                f"Could not send email to {email.recipient_email} with subject: {email.subject} via Mailjet: {exc!r}"
            ) from exc

        if response_json.get("Messages", [{}])[0].get("Status") != "success":
            raise SendingEmailFailedException(
                f"Mailjet API returned non-success status for email to {email.recipient_email} "
                f"with subject: {email.subject}. Response: {response_json}"
            )
        logger.info(f"Successfully sent email with mailjet to {email.recipient_email} with subject: {email.subject}")

    async def verify(self, credentials: dict, sender: EmailSender) -> None:
        try:
            async with (
                ClientSession(timeout=VERIFY_TIMEOUT) as session,
                session.get(SENDER_ENDPOINT, params={"Limit": "1000"}, auth=_auth(credentials)) as response,
            ):
                if response.status == 401:
                    raise InvalidEmailCredentialsException("Mailjet rejected the API key or secret.")
                if response.status != 200:
                    text = await response.text()
                    raise InvalidEmailCredentialsException(
                        f"Could not check the Mailjet account (status {response.status}): {text}"
                    )
                senders = (await response.json()).get("Data", [])
        except TimeoutError as exc:
            raise InvalidEmailCredentialsException("Mailjet did not respond in time. Please try again.") from exc
        except (ClientError, ValueError) as exc:
            # ValueError: a 200 whose body isn't JSON
            raise InvalidEmailCredentialsException(f"Could not check the Mailjet account: {exc!r}") from exc

        if not sender_is_validated(senders, sender.email):
            raise InvalidEmailCredentialsException(
                f"'{sender.email}' is not a validated sender in this Mailjet account. Validate the address or its "
                "domain in Mailjet (Account settings → Sender domains & addresses) first."
            )
