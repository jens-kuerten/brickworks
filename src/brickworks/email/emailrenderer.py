import gettext
import re
from importlib import resources

import aiohttp
from jinja2 import ChoiceLoader, Environment, PackageLoader

from brickworks.common.models.tenant_model import TenantModel
from brickworks.common.models.user_model import UserModel
from brickworks.common.services.configuration_service import ConfigurationService
from brickworks.config import get_bricks
from brickworks.email.email import send_email
from brickworks.email.models.email_connector_model import EmailConnectorModel
from brickworks.email.schemas import EmailAttachment


def load_package_translations(pkg: str, lang_code: str) -> gettext.NullTranslations:
    try:
        localedir = resources.files(pkg) / "locale"
        return gettext.translation(
            domain="emails",
            localedir=str(localedir),
            languages=[lang_code],
            fallback=True,
        )
    except Exception:
        return gettext.NullTranslations()


def setup_env(lang_code: str) -> Environment:
    bricks = get_bricks()
    translations: list[gettext.NullTranslations] = []
    loaders: list[PackageLoader] = []
    for brick in bricks:
        try:
            loader = PackageLoader(brick.module_id, "templates/email")
            loaders.append(loader)
            brick_translation = load_package_translations(brick.module_id, lang_code)
            translations.append(brick_translation)
        except ValueError:
            # If the brick doesn't have email templates, just skip it
            continue
    env = Environment(
        loader=ChoiceLoader(loaders),
        autoescape=True,
        extensions=["jinja2.ext.i18n"],
    )

    translation = gettext.NullTranslations()
    for brick_translation in translations:
        translation.add_fallback(brick_translation)

    env.install_gettext_translations(translation)  # type: ignore
    return env


def render_email(template_name: str, locale: str, context: dict) -> str:
    env = setup_env(lang_code=locale)
    template = env.get_template(template_name)
    rendered = template.render(**context)
    return rendered


def extract_title(rendered_email: str) -> str:
    match = re.search(r"<title>(.*?)</title>", rendered_email, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


async def build_tenant_branding(tenant_uuid: str) -> tuple[dict, list[EmailAttachment]]:
    """Company name/logo/website context shared by every templated email, plus the logo as an
    inline attachment (many mail clients block remote images by default; an embedded `cid:` image
    renders immediately). Factored out of send_email_with_template so a caller that isn't sending
    to a UserModel (e.g. form_completion_email_service.py, which emails a ContactModel) can still
    get the same branding without needing a user - this only ever needed the tenant."""
    company_name_config = await ConfigurationService.get_configuration(tenant_uuid=tenant_uuid, key="bw_company_name")
    logo_url_config = await ConfigurationService.get_configuration(tenant_uuid=tenant_uuid, key="bw_logo")
    tenant = await TenantModel.get_one_or_none(where=(TenantModel.uuid == tenant_uuid))
    if not tenant:
        raise ValueError("Tenant not found.")
    website_url = "https://" + tenant.domain
    if not company_name_config:
        raise ValueError("Company name configuration (bw_company_name) is required to send emails.")
    company_name = company_name_config.value
    logo_url = logo_url_config.file_url if logo_url_config else None

    attachments: list[EmailAttachment] = []
    if logo_url:
        async with aiohttp.ClientSession() as session, session.get(logo_url) as response:
            if response.status == 200:
                logo_data = await response.read()
                logo_attachment = EmailAttachment(
                    filename="logo.png",
                    data=logo_data,
                    content_type="image/png",
                    inline=True,
                    content_id="logo",
                )
                attachments.append(logo_attachment)
                logo_url = f"cid:{logo_attachment.content_id}"  # Use the content ID as the URL in the email

    return {"company_name": company_name, "logo_url": logo_url, "website_url": website_url}, attachments


async def send_email_with_template(
    user: UserModel,
    template_name: str,
    context: dict | None = None,
    title: str | None = None,
    attachments: list[EmailAttachment] | None = None,
    connector: EmailConnectorModel | None = None,
) -> None:
    context = context or {}
    branding_context, branding_attachments = await build_tenant_branding(user.tenant_uuid)
    context.update(branding_context)
    context["user"] = user
    attachments = [*(attachments or []), *branding_attachments]

    rendered_email = render_email(template_name, user.locale, context)
    subject = title or extract_title(rendered_email)
    if not subject:
        raise ValueError(f"Email template '{template_name}' does not contain a title and no title was provided.")
    await send_email(
        tenant_uuid=user.tenant_uuid,
        recipient_email=user.email,
        subject=subject,
        body_html=rendered_email,
        attachments=attachments,
        connector=connector,
    )
