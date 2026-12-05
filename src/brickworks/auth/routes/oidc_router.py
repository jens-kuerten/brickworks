import logging
import urllib.parse
from typing import Any, cast

from authlib.integrations.base_client import OAuthError
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import RedirectResponse
from starlette.requests import Request

from brickworks.auth.exceptions import RegistrationDisabledException
from brickworks.auth.models import VerificationModel
from brickworks.auth.oidc.providers import get_oidc_provider
from brickworks.common.models.session_model import AuthSessionModel
from brickworks.common.models.tenant_model import TenantModel

logger = logging.getLogger(__name__)
oidc_router = r = APIRouter(prefix="/oidc", tags=["oidc"])


def add_query_param(url: str, **params: str) -> str:
    """Add or update query parameters in a URL."""
    parsed = urllib.parse.urlparse(url)
    query = dict(urllib.parse.parse_qsl(parsed.query))
    query.update(params)
    new_query = urllib.parse.urlencode(query)
    return urllib.parse.urlunparse(parsed._replace(query=new_query))


@r.get("/login/{provider_name}")
async def login_oidc(request: Request, provider_name: str, redirect_uri: str) -> RedirectResponse:
    """
    Starts the OIDC login flow.
    Will redirect the user to the OIDC provider for authentication.
    If the login is successful, the user will be redirected back to the redirect_uri with a
    code in the query parameters to exchange for tokens.
    """
    # check that the redirect_uri domain matches a tenant
    tenant = await TenantModel.get_by_domain(redirect_uri)

    if not tenant:
        logger.error(f"Tenant not found for domain {redirect_uri}")
        # Don't redirect to unvalidated URL - could be attacker controlled
        raise HTTPException(status_code=400, detail="Invalid redirect_uri")

    # Validate redirect_uri uses HTTPS (except localhost for dev)
    parsed_redirect = urllib.parse.urlparse(redirect_uri)
    if parsed_redirect.scheme != "https" and not (
        parsed_redirect.scheme == "http" and "localhost" in parsed_redirect.netloc
    ):
        logger.error(f"Redirect URI must use HTTPS: {redirect_uri}")
        raise HTTPException(status_code=400, detail="Invalid redirect_uri")

    request.session["redirect_uri"] = redirect_uri

    request.session["tenant_uuid"] = tenant.uuid
    oidc_provider = get_oidc_provider(provider_name)

    # we need to help out mypy here, because authlib isn't typed
    response: RedirectResponse = await oidc_provider.client.authorize_redirect(
        request, request.url_for("redirect_oidc", provider_name=provider_name)
    )
    return response


@r.get("/redirect/{provider_name}")
async def redirect_oidc(request: Request, provider_name: str) -> Response:
    """
    This is the redirect URL that the OIDC provider will call after the user has logged in.
    If the login was successful we set the user in the session and redirect to the POST_LOGIN_REDIRECT_URI.
    """

    redirect_uri: str = request.session.pop("redirect_uri", "/")
    redirect_uri = redirect_uri.strip()
    tenant_uuid: str | None = request.session.pop("tenant_uuid", None)
    if not tenant_uuid:
        logger.error("No tenant_uuid in session")
        return RedirectResponse(url=add_query_param(redirect_uri, error="no_tenant"))

    oidc_provider = get_oidc_provider(provider_name)

    try:
        id_token = cast(dict[str, Any], await oidc_provider.client.authorize_access_token(request))

        user = await oidc_provider.get_or_create_user_from_id_token(id_token=id_token, tenant_uuid=tenant_uuid)

        session = await AuthSessionModel.create(user_uuid=user.uuid, tenant_uuid=tenant_uuid)
    except RegistrationDisabledException:
        return RedirectResponse(url=add_query_param(redirect_uri, error="registration_disabled"))
    except OAuthError as error:
        logger.error(f"OAuthError: {error.error} - {error.description}")
        return RedirectResponse(url=add_query_param(redirect_uri, error="oauth_error"))

    verification = await VerificationModel.create(tenant_uuid=tenant_uuid, scope="session", value=session.uuid)

    return RedirectResponse(url=add_query_param(redirect_uri, code=verification.code))
