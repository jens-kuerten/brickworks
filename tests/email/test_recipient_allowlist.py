from unittest.mock import AsyncMock, patch

import pytest

from brickworks.email import email as email_module
from brickworks.email.email import is_recipient_allowed, send_email
from brickworks.email.transports.smtp_transport import SmtpTransport
from tests.brickworks.common.util import create_test_tenant


@pytest.fixture
def smtp_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "MAILJET_API_KEY": "",
        "EMAIL_SMTP_SERVER": "localhost",
        "EMAIL_SMTP_USER": "user",
        "EMAIL_SMTP_PASSWORD": "password",
        "EMAIL_SMTP_FROM": "from@example.com",
    }.items():
        monkeypatch.setattr(email_module.settings, key, value)


@pytest.mark.parametrize(
    ("allowlist", "recipient", "allowed"),
    [
        ("", "anyone@example.com", True),
        ("  ", "anyone@example.com", True),
        ("dev@example.com", "dev@example.com", True),
        ("dev@example.com", "Dev@Example.com ", True),
        ("dev@example.com", "other@example.com", False),
        ("@example.com", "anyone@example.com", True),
        ("@example.com", "anyone@sub.example.com", False),
        ("@example.com", "anyone@example.com.evil.org", False),
        ("a@x.org, @example.com", "a@x.org", True),
        ("a@x.org, @example.com", "b@x.org", False),
    ],
)
def test_is_recipient_allowed(monkeypatch: pytest.MonkeyPatch, allowlist: str, recipient: str, allowed: bool) -> None:
    monkeypatch.setattr(email_module.settings, "EMAIL_RECIPIENT_ALLOWLIST", allowlist)
    assert is_recipient_allowed(recipient) is allowed


async def test_blocked_recipient_is_skipped_without_error(
    monkeypatch: pytest.MonkeyPatch, smtp_configured: None
) -> None:
    tenant_uuid = await create_test_tenant()
    monkeypatch.setattr(email_module.settings, "EMAIL_RECIPIENT_ALLOWLIST", "@example.com")
    with patch.object(SmtpTransport, "send", new_callable=AsyncMock) as smtp:
        await send_email(tenant_uuid, "parent@gmail.com", "Subject", body_plain="hi")
        smtp.assert_not_called()


async def test_allowed_recipient_is_sent(monkeypatch: pytest.MonkeyPatch, smtp_configured: None) -> None:
    tenant_uuid = await create_test_tenant()
    monkeypatch.setattr(email_module.settings, "EMAIL_RECIPIENT_ALLOWLIST", "@example.com")
    with patch.object(SmtpTransport, "send", new_callable=AsyncMock) as smtp:
        await send_email(tenant_uuid, "dev@example.com", "Subject", body_plain="hi")
        smtp.assert_awaited_once()
