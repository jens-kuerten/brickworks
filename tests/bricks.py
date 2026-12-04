"""Brick configuration used by the test suite and `mason db upgrade` in CI (via BW_CONFIG_PATH)."""

from brickworks.auth import BrickworksAuth
from brickworks.common import BrickworksCommon
from brickworks.config import BrickConfig
from brickworks.core import BrickworksCore
from brickworks.email.brickconfig import BrickworksEmail

BRICKS: list[BrickConfig] = [
    BrickworksAuth(
        email_verify_route="/auth/verify",
        password_reset_route="/auth/reset",
        magic_login_route="/auth/magic-login",
        family_invitation_route="/family/accept-invitation",
    ),  # nosec
    BrickworksCore(),
    BrickworksCommon(),
    BrickworksEmail(),
]
