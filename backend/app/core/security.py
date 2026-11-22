from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings


JWT_ALGORITHM = "HS256"
password_hasher = PasswordHasher()
_DUMMY_PASSWORD_HASH = password_hasher.hash("not-a-real-user-password")


class JWTConfigurationError(RuntimeError):
    pass


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def verify_unknown_user_password(password: str) -> None:
    verify_password(_DUMMY_PASSWORD_HASH, password)


def _signing_key() -> str:
    key = settings.jwt_secret_key
    if key is None or len(key.encode("utf-8")) < 32:
        raise JWTConfigurationError(
            "JWT_SECRET_KEY must contain at least 32 bytes of secret material"
        )
    return key


def create_access_token(user_id: int, token_version: int = 1, *, hq: bool = False) -> tuple[str, int]:
    expires_in = settings.access_token_expire_minutes * 60
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": str(user_id),
        "v": token_version,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    if hq:
        # Only the /hq sign-in (password + authenticator code) sets this.
        claims["hq"] = True
    token = jwt.encode(claims, _signing_key(), algorithm=JWT_ALGORITHM)
    return token, expires_in


HQ_CHALLENGE_PURPOSE = "hq-second-step"
HQ_CHALLENGE_MINUTES = 5


def create_hq_challenge(user_id: int, token_version: int = 1) -> str:
    """Short-lived proof that the HQ password step passed (not an access token)."""
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "v": token_version,
            "purpose": HQ_CHALLENGE_PURPOSE,
            "iat": now,
            "exp": now + timedelta(minutes=HQ_CHALLENGE_MINUTES),
        },
        _signing_key(),
        algorithm=JWT_ALGORITHM,
    )


def decode_hq_challenge(token: str) -> dict[str, object]:
    claims = jwt.decode(
        token, _signing_key(), algorithms=[JWT_ALGORITHM], options={"require": ["sub", "iat", "exp"]}
    )
    if claims.get("purpose") != HQ_CHALLENGE_PURPOSE:
        raise jwt.InvalidTokenError("Not an HQ challenge")
    return claims


def decode_access_token(token: str) -> dict[str, object]:
    claims = jwt.decode(
        token,
        _signing_key(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "iat", "exp"]},
    )
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.isdecimal() or int(subject) < 1:
        raise jwt.InvalidTokenError("Invalid subject")
    if claims.get("purpose") is not None:
        # Challenge tokens (e.g. the HQ second step) never work as access tokens.
        raise jwt.InvalidTokenError("Not an access token")
    return claims
