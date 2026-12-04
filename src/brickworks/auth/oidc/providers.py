from brickworks.auth.env import settings
from brickworks.auth.oidc.base_provider import OIDCProviderBase
from brickworks.auth.oidc.google_provider import GoogleProvider

PROVIDERS = {
    "google": GoogleProvider(
        name="google", client_id=settings.GOOGLE_CLIENT_ID, client_secret=settings.GOOGLE_CLIENT_SECRET
    )
}


def get_oidc_provider(name: str) -> OIDCProviderBase:
    provider = PROVIDERS.get(name)
    if not provider:
        raise ValueError(f"Provider {name} not found!")
    return provider
