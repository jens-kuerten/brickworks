from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest

from brickworks.email import email as email_module
from brickworks.email.email import send_email
from brickworks.email.exceptions import InvalidEmailCredentialsException, SendingEmailFailedException
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.transports.base_transport import EmailSender
from brickworks.email.transports.mailjet_transport import MailjetTransport, sender_is_validated
from brickworks.email.transports.smtp_transport import SmtpTransport, _tls_kwargs
from tests.brickworks.common.util import create_test_tenant


@pytest.fixture(autouse=True)
def platform_default_is_mailjet(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "MAILJET_API_KEY": "platform-key",
        "MAILJET_API_SECRET": "platform-secret",
        "MAILJET_FROM_EMAIL": "noreply@platform.example",
        "MAILJET_FROM_NAME": "Platform",
        "MAILJET_REPLY_TO_EMAIL": "support@platform.example",
        "EMAIL_RECIPIENT_ALLOWLIST": "",
    }.items():
        monkeypatch.setattr(email_module.settings, key, value)


@pytest.fixture
def transports() -> Iterator[tuple[AsyncMock, AsyncMock]]:
    with (
        patch.object(MailjetTransport, "send", new_callable=AsyncMock) as mailjet,
        patch.object(SmtpTransport, "send", new_callable=AsyncMock) as smtp,
    ):
        yield mailjet, smtp


async def _smtp_connector(tenant_uuid: str, is_active: bool = True) -> EmailConnectorModel:
    return await EmailConnectorModel(
        tenant_uuid=tenant_uuid,
        provider="smtp",
        credentials={"host": "smtp.tenant.example", "username": "u", "password": "p"},
        from_email="office@tenant.example",
        from_name="Tenant Office",
        reply_to_email=None,
        is_active=is_active,
    ).persist()


async def test_tenant_without_connector_uses_platform_default(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    tenant_uuid = await create_test_tenant()

    await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>")

    smtp.assert_not_called()
    (call,) = mailjet.await_args_list
    credentials, sender, email = call.args
    assert credentials == {"api_key": "platform-key", "api_secret": "platform-secret"}
    assert sender.email == "noreply@platform.example"
    assert email.recipient_email == "someone@example.com"


async def test_active_tenant_connector_is_used(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    tenant_uuid = await create_test_tenant()
    await _smtp_connector(tenant_uuid)

    await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>")

    mailjet.assert_not_called()
    (call,) = smtp.await_args_list
    credentials, sender, _ = call.args
    assert credentials["host"] == "smtp.tenant.example"
    assert (sender.email, sender.name) == ("office@tenant.example", "Tenant Office")


async def test_inactive_tenant_connector_is_ignored(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    tenant_uuid = await create_test_tenant()
    await _smtp_connector(tenant_uuid, is_active=False)

    await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>")

    smtp.assert_not_called()
    mailjet.assert_awaited_once()


async def test_other_tenants_connector_is_not_used(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    tenant_uuid = await create_test_tenant()
    other_tenant_uuid = await create_test_tenant(name="other", domain="other.example.com")
    await _smtp_connector(other_tenant_uuid)

    await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>")

    smtp.assert_not_called()
    mailjet.assert_awaited_once()


async def test_failing_tenant_connector_does_not_fall_back(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    smtp.side_effect = SendingEmailFailedException("smtp down")
    tenant_uuid = await create_test_tenant()
    await _smtp_connector(tenant_uuid)

    with pytest.raises(SendingEmailFailedException):
        await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>")

    mailjet.assert_not_called()


async def test_explicit_connector_is_used_even_when_inactive(transports: tuple[AsyncMock, AsyncMock]) -> None:
    mailjet, smtp = transports
    tenant_uuid = await create_test_tenant()
    connector = await _smtp_connector(tenant_uuid, is_active=False)

    await send_email(tenant_uuid, "someone@example.com", "Subject", body_html="<p>hi</p>", connector=connector)

    mailjet.assert_not_called()
    smtp.assert_awaited_once()


async def test_allowlist_applies_to_tenant_connectors(
    monkeypatch: pytest.MonkeyPatch, transports: tuple[AsyncMock, AsyncMock]
) -> None:
    _, smtp = transports
    monkeypatch.setattr(email_module.settings, "EMAIL_RECIPIENT_ALLOWLIST", "@example.com")
    tenant_uuid = await create_test_tenant()
    await _smtp_connector(tenant_uuid)

    await send_email(tenant_uuid, "parent@gmail.com", "Subject", body_html="<p>hi</p>")

    smtp.assert_not_called()


@pytest.mark.parametrize(
    ("senders", "from_email", "validated"),
    [
        ([{"Email": "office@tenant.example", "Status": "Active"}], "office@tenant.example", True),
        ([{"Email": "Office@Tenant.example", "Status": "Active"}], "office@tenant.example", True),
        ([{"Email": "*@tenant.example", "Status": "Active"}], "anyone@tenant.example", True),
        ([{"Email": "office@tenant.example", "Status": "Inactive"}], "office@tenant.example", False),
        ([{"Email": "*@tenant.example", "Status": "Active"}], "office@sub.tenant.example", False),
        ([{"Email": "other@tenant.example", "Status": "Active"}], "office@tenant.example", False),
        ([], "office@tenant.example", False),
    ],
)
def test_mailjet_sender_is_validated(senders: list[dict], from_email: str, validated: bool) -> None:
    assert sender_is_validated(senders, from_email) is validated


@pytest.mark.parametrize(
    ("credentials", "valid"),
    [
        ({"host": "h", "username": "u", "password": "p"}, True),
        ({"host": "h", "username": "u", "password": "p", "port": "465", "tls_mode": "tls"}, True),
        ({"host": "h", "username": "u", "password": "p", "tls_mode": "none"}, True),
        ({"host": "h", "username": "u"}, False),
        ({"host": "h", "username": "u", "password": "p", "port": "abc"}, False),
        ({"host": "h", "username": "u", "password": "p", "port": "70000"}, False),
        ({"host": "h", "username": "u", "password": "p", "tls_mode": "ssl"}, False),
        ({"host": "h", "username": "u", "password": "p", "start_tls": "true"}, False),
        ({"host": "h", "username": "u", "password": "p", "api_key": "x"}, False),
    ],
)
def test_smtp_credentials_shape(credentials: dict, valid: bool) -> None:
    if valid:
        SmtpTransport.validate_credentials_shape(credentials)
    else:
        with pytest.raises(ValueError):
            SmtpTransport.validate_credentials_shape(credentials)


@pytest.mark.parametrize(
    ("tls_mode", "expected"),
    [
        (None, {"use_tls": False, "start_tls": True}),
        ("starttls", {"use_tls": False, "start_tls": True}),
        # implicit TLS (port 465): STARTTLS against such a server just hangs
        ("tls", {"use_tls": True, "start_tls": False}),
        ("none", {"use_tls": False, "start_tls": False}),
    ],
)
def test_smtp_tls_mode(tls_mode: str | None, expected: dict) -> None:
    credentials = {"host": "h"} if tls_mode is None else {"host": "h", "tls_mode": tls_mode}
    assert _tls_kwargs(credentials) == expected


async def test_mailjet_verify_timeout_is_a_readable_error() -> None:
    with (
        patch("aiohttp.ClientSession.get", side_effect=TimeoutError()),
        pytest.raises(InvalidEmailCredentialsException, match="did not respond in time"),
    ):
        await MailjetTransport().verify({"api_key": "k", "api_secret": "s"}, EmailSender(email="a@b.example"))
