"""Harbour HQ sign-in at /hq: password, then an authenticator code (two steps).

Step 1 (password) returns a 5-minute *challenge* — never an access token. The
first time, it also returns a new authenticator secret (QR code + text key);
the secret only becomes active once a correct code from the app confirms it.

Step 2 (code) checks the code against the active secret (or confirms the new
one), refuses a code that was already used, and issues an access token marked
as an HQ session. Only HQ sessions reach the HQ console (see app.core.authz).

Lost phone: run ``python scripts/reset_hq_two_step.py <email>`` on the server.
Local demos: ``HQ_TWO_FACTOR_REQUIRED=false`` in backend/.env makes the password
alone open HQ (an HQ session is still required for the console).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import jwt
from sqlalchemy.orm import Session

from app.core import totp
from app.core.config import settings
from app.core.security import create_access_token, create_hq_challenge, decode_hq_challenge
from app.db.models import User
from app.services.auth import authenticate_user


class HQSignInFailed(Exception):
    def __init__(self, message: str = "Those details didn't work. Check them and try again.") -> None:
        super().__init__(message)
        self.message = message


def _audit(database: Session, user: User, action: str, summary: str, outcome: str = "SUCCESS") -> None:
    from app.services.platform_admin import record_audit

    record_audit(database, user, action, "USER", user.id, summary, outcome=outcome, user_id=user.id)


def password_step(database: Session, email: str, password: str) -> dict[str, Any]:
    user = authenticate_user(database, email, password)
    if user is None or not user.is_platform_admin:
        # Same answer for "no such account" and "not an HQ account".
        raise HQSignInFailed
    if not settings.hq_two_factor_required:
        # Local demo setting (HQ_TWO_FACTOR_REQUIRED=false in backend/.env):
        # the password alone opens HQ. Never use this on a real server.
        _audit(database, user, "HQ_SIGNED_IN", "Signed in to Harbour HQ (two-step switched off)")
        database.commit()
        token, expires_in = create_access_token(user.id, user.token_version, hq=True)
        return {"access_token": token, "token_type": "bearer", "expires_in": expires_in, "two_step": False}
    result: dict[str, Any] = {
        "challenge": create_hq_challenge(user.id, user.token_version),
        "setup_required": user.totp_secret is None,
    }
    if user.totp_secret is None:
        if user.totp_pending_secret is None:
            user.totp_pending_secret = totp.new_secret()
            database.commit()
        uri = totp.provisioning_uri(user.totp_pending_secret, user.email, settings.hq_totp_issuer)
        result.update(
            {
                "secret": user.totp_pending_secret,
                "otpauth_uri": uri,
                "qr_svg": totp.qr_svg_data_uri(uri),
            }
        )
    return result


def code_step(database: Session, challenge: str, code: str) -> dict[str, Any]:
    try:
        claims = decode_hq_challenge(challenge)
        user = database.get(User, int(str(claims["sub"])))
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise HQSignInFailed("This sign-in has expired. Start again.") from None
    if user is None or not user.is_active or not user.is_platform_admin:
        raise HQSignInFailed("This sign-in has expired. Start again.")
    if claims.get("v") is not None and claims.get("v") != user.token_version:
        raise HQSignInFailed("This sign-in has expired. Start again.")
    setting_up = user.totp_secret is None
    secret = user.totp_pending_secret if setting_up else user.totp_secret
    if secret is None:
        raise HQSignInFailed("This sign-in has expired. Start again.")
    step = totp.verify(secret, code, last_step=user.totp_last_step)
    if step is None:
        _audit(database, user, "HQ_SIGN_IN_CODE_REJECTED", "Wrong or reused authenticator code", "FAILURE")
        database.commit()
        raise HQSignInFailed("That code didn't match. Use the newest 6-digit code from your authenticator app.")
    user.totp_last_step = step
    if setting_up:
        user.totp_secret = secret
        user.totp_pending_secret = None
        user.totp_enabled_at = datetime.now(UTC)
        _audit(database, user, "HQ_TWO_STEP_ENABLED", "Two-step sign-in switched on")
    _audit(database, user, "HQ_SIGNED_IN", "Signed in to Harbour HQ")
    database.commit()
    token, expires_in = create_access_token(user.id, user.token_version, hq=True)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}


def reset_two_step(database: Session, user: User) -> None:
    """Server-side recovery: the next /hq sign-in sets up a new authenticator."""
    user.totp_secret = None
    user.totp_pending_secret = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.token_version = (user.token_version or 1) + 1  # ends open HQ sessions
    _audit(database, user, "HQ_TWO_STEP_RESET", "Two-step sign-in reset from the server")
    database.commit()
