from typing import NoReturn

from sqlalchemy.exc import IntegrityError

from brickworks.core.exceptions import DuplicateException
from brickworks.email.exceptions import InvalidEmailCredentialsException
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.schemas.email_connector_schemas import EmailConnectorSenderSchema
from brickworks.email.transports import EmailSender, get_email_transport


def connector_sender(connector: EmailConnectorModel) -> EmailSender:
    return EmailSender(email=connector.from_email, name=connector.from_name, reply_to=connector.reply_to_email)


def schema_sender(sender: EmailConnectorSenderSchema) -> EmailSender:
    return EmailSender(email=sender.from_email, name=sender.from_name, reply_to=sender.reply_to_email)


def _without_blank(credentials: dict[str, str]) -> dict[str, str]:
    """An empty value means "unset this field" - so a prefilled optional field (an SMTP port) can be cleared back to
    its default. The frontend never sends a blank secret it didn't mean to clear: blank secrets are left out."""
    return {k: v for k, v in credentials.items() if v != ""}


def _raise_on_constraint_race(exc: IntegrityError) -> NoReturn:
    """The duplicate-provider and one-active checks are read-then-write; a concurrent request can still win the race
    and trip the constraint itself. Turn that into a 409 instead of a 500."""
    if "uq_bw_email_connector_tenant_provider" in str(exc.orig):
        raise DuplicateException("An email connector for this provider already exists.") from exc
    if "uq_bw_email_connector_tenant_active" in str(exc.orig):
        raise DuplicateException("Another email connector was activated at the same time. Please reload.") from exc
    raise exc


class EmailConnectorService:
    @staticmethod
    async def get_active(tenant_uuid: str) -> EmailConnectorModel | None:
        return await EmailConnectorModel.get_one_or_none(
            where=EmailConnectorModel.is_active.is_(True), tenant_uuid=tenant_uuid
        )

    @staticmethod
    async def create(
        tenant_uuid: str,
        provider: str,
        credentials: dict[str, str],
        sender: EmailConnectorSenderSchema,
        is_active: bool,
    ) -> EmailConnectorModel:
        existing = await EmailConnectorModel.get_one_or_none(
            where=EmailConnectorModel.provider == provider, tenant_uuid=tenant_uuid
        )
        if existing:
            raise DuplicateException(f"An email connector for '{provider}' already exists.")
        credentials = _without_blank(credentials)
        await EmailConnectorService._verify(provider, credentials, schema_sender(sender))
        try:
            connector = await EmailConnectorModel(
                tenant_uuid=tenant_uuid,
                provider=provider,
                credentials=credentials,
                from_email=sender.from_email,
                from_name=sender.from_name,
                reply_to_email=sender.reply_to_email,
                is_active=False,
            ).persist()
        except IntegrityError as exc:
            _raise_on_constraint_race(exc)
        if is_active:
            await EmailConnectorService.activate(connector)
        return connector

    @staticmethod
    async def update(
        connector: EmailConnectorModel,
        credentials: dict[str, str] | None,
        sender: EmailConnectorSenderSchema | None,
        is_active: bool | None,
    ) -> EmailConnectorModel:
        if credentials is not None or sender is not None:
            # A merge, not a full replace, like PaymentConnectorService.update_credentials: secrets are never
            # handed back out (only configured_fields), so the admin can't resend the ones they aren't changing.
            new_credentials = _without_blank({**connector.credentials, **(credentials or {})})
            new_sender = schema_sender(sender) if sender else connector_sender(connector)
            # Either change can break sending (a new from address may not be validated in Mailjet), so re-verify -
            # before touching the model, so a rejected update leaves it exactly as it was.
            await EmailConnectorService._verify(connector.provider, new_credentials, new_sender)
            connector.credentials = new_credentials
            connector.from_email = new_sender.email
            connector.from_name = new_sender.name or ""
            connector.reply_to_email = new_sender.reply_to
            await connector.persist()

        if is_active is True and not connector.is_active:
            await EmailConnectorService.activate(connector)
        elif is_active is False and connector.is_active:
            connector.is_active = False
            await connector.persist()
        return connector

    @staticmethod
    async def activate(connector: EmailConnectorModel) -> None:
        """Make this the tenant's sending connector, deactivating whichever one was before (radio-button
        semantics) - flushed first, so the partial unique index never sees two active rows."""
        try:
            current = await EmailConnectorService.get_active(connector.tenant_uuid)
            if current and current.uuid != connector.uuid:
                current.is_active = False
                await current.persist()
            connector.is_active = True
            await connector.persist()
        except IntegrityError as exc:
            _raise_on_constraint_race(exc)

    @staticmethod
    async def _verify(provider: str, credentials: dict, sender: EmailSender) -> None:
        transport = get_email_transport(provider)
        try:
            transport.validate_credentials_shape(credentials)
        except ValueError as exc:
            raise InvalidEmailCredentialsException(msg=str(exc)) from exc
        await transport.verify(credentials, sender)
