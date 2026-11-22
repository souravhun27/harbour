import hashlib
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    hash_password,
    verify_password,
    verify_unknown_user_password,
)
from app.db.enums import MembershipRole, MembershipStatus
from app.db.models import Organization, OrganizationMembership, PasswordResetToken, User
from app.schemas.auth import RegisterRequest
from app.services.email import EmailDeliveryError, send_password_reset_email
from app.services.organizations import organization_slug

logger = logging.getLogger("harbour.auth")

# Test hook to inspect latest generated token during test runs without exposing in production logs
_LAST_GENERATED_RESET_TOKEN_FOR_TESTS: str | None = None


class RegistrationConflict(Exception):
    pass


class BootstrapConfigurationError(Exception):
    pass


class PasswordResetError(Exception):
    pass


def register_user(
    database: Session, request: RegisterRequest
) -> tuple[User, Organization, OrganizationMembership]:
    email = request.email.strip().lower()
    slug = organization_slug(request.organization_name)
    try:
        with database.begin():
            existing_user = database.scalar(
                select(User).where(func.lower(User.email) == email)
            )
            existing_organization = database.scalar(
                select(Organization.id).where(Organization.slug == slug)
            )
            if existing_user is not None or existing_organization is not None:
                raise RegistrationConflict

            user = User(
                email=email,
                password_hash=hash_password(request.password),
                full_name=request.full_name,
            )
            organization = Organization(
                name=request.organization_name,
                slug=slug,
                organization_type=request.organization_type,
            )
            database.add_all([user, organization])
            database.flush()
            membership = OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role=MembershipRole.OWNER,
                status=MembershipStatus.ACTIVE,
            )
            database.add(membership)
            database.flush()
    except IntegrityError as exc:
        raise RegistrationConflict from exc
    return user, organization, membership


def authenticate_user(database: Session, email: str, password: str) -> User | None:
    normalized_email = email.strip().lower()
    user = database.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    if user is None:
        verify_unknown_user_password(password)
        return None
    if not verify_password(user.password_hash, password) or not user.is_active:
        return None
    return user


def bootstrap_platform_admin(database: Session) -> tuple[User, bool]:
    email = (settings.admin_email or "").strip().lower()
    password = settings.admin_password
    if bool(email) != bool(password):
        raise BootstrapConfigurationError(
            "ADMIN_EMAIL and ADMIN_PASSWORD must be configured together"
        )
    if not email or password is None:
        raise BootstrapConfigurationError(
            "ADMIN_EMAIL and ADMIN_PASSWORD are required"
        )
    if len(email) > 320 or not re.fullmatch(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise BootstrapConfigurationError("ADMIN_EMAIL is not a valid email address")
    if len(password) < 12 or len(password) > 128:
        raise BootstrapConfigurationError(
            "ADMIN_PASSWORD must contain between 12 and 128 characters"
        )

    with database.begin():
        user = database.scalar(
            select(User).where(func.lower(User.email) == email)
        )
        created = user is None
        if user is None:
            user = User(
                email=email,
                full_name="Platform Administrator",
                password_hash=hash_password(password),
                is_platform_admin=True,
            )
            database.add(user)
        elif not user.is_platform_admin:
            user.is_platform_admin = True
        database.flush()
    return user, created


def send_reset_email(recipient_email: str, reset_url: str) -> bool:
    """Send reset email using the configured transactional email provider (Resend or SMTP)."""
    return send_password_reset_email(recipient_email, reset_url)


def request_password_reset(database: Session, email: str) -> None:
    global _LAST_GENERATED_RESET_TOKEN_FOR_TESTS
    normalized_email = email.strip().lower()

    user = database.scalar(
        select(User).where(func.lower(User.email) == normalized_email, User.is_active.is_(True))
    )

    if user is None:
        # Constant-time dummy work to mitigate user enumeration timing attacks
        verify_unknown_user_password("dummy-password-check")
        _LAST_GENERATED_RESET_TOKEN_FOR_TESTS = None
        return

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.password_reset_expire_minutes)

    # Invalidate previous unexpired reset tokens for this user
    database.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
    )

    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    database.add(reset_record)

    reset_url = f"{settings.effective_frontend_url}/reset-password?token={raw_token}"
    _LAST_GENERATED_RESET_TOKEN_FOR_TESTS = raw_token

    # Deliver the email before committing the token transaction.
    # If the provider fails, roll back so no un-delivered token is stored.
    try:
        send_reset_email(user.email, reset_url)
    except EmailDeliveryError:
        database.rollback()
        raise

    database.commit()


def reset_password_with_token(database: Session, raw_token: str, new_password: str) -> None:
    token_clean = raw_token.strip()
    if not token_clean:
        raise PasswordResetError("Invalid or expired password reset token")

    token_hash = hashlib.sha256(token_clean.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)

    record = database.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    )
    if record is None:
        raise PasswordResetError("Invalid or expired password reset token")

    user = database.scalar(
        select(User).where(User.id == record.user_id, User.is_active.is_(True))
    )
    if user is None:
        raise PasswordResetError("Invalid or expired password reset token")

    if len(new_password) < 12 or len(new_password) > 128:
        raise ValueError("Password must contain between 12 and 128 characters")

    # Update password and increment token_version to invalidate all existing sessions
    user.password_hash = hash_password(new_password)
    user.token_version = getattr(user, "token_version", 1) + 1
    record.used_at = now
    database.commit()
