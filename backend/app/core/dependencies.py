from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.enums import MembershipRole, MembershipStatus
from app.db.models import Organization, OrganizationMembership, User
from app.db.session import get_db
from app.core.security import JWTConfigurationError, decode_access_token


_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    database: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = decode_access_token(credentials.credentials)
        user_id = int(claims["sub"])
    except (jwt.PyJWTError, JWTConfigurationError, KeyError, TypeError, ValueError):
        raise _unauthorized() from None

    user = database.scalar(
        select(User)
        .options(
            selectinload(User.memberships).selectinload(
                OrganizationMembership.organization
            )
        )
        .where(User.id == user_id)
    )
    if user is None or not user.is_active:
        raise _unauthorized()
    token_version = claims.get("v")
    if token_version is not None and token_version != getattr(user, "token_version", 1):
        raise _unauthorized()
    # Request-local flag read by app.core.authz for HQ actions (not stored).
    user.hq_session = claims.get("hq") is True and user.is_platform_admin
    return user


def require_platform_admin(
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> User:
    from app.core.authz import Action, AuthorizationForbidden, authorize

    try:
        authorize(database, current_user, None, Action.HQ_CONSOLE)
    except AuthorizationForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )
    return current_user


def require_organization_role(
    *allowed_roles: MembershipRole,
) -> Callable[..., OrganizationMembership]:
    if not allowed_roles:
        raise ValueError("At least one organization role is required")
    accepted_roles = frozenset(allowed_roles)

    def dependency(
        request: Request,
        current_user: User = Depends(get_current_user),
        database: Session = Depends(get_db),
    ) -> OrganizationMembership:
        raw_organization_id = request.path_params.get("organization_id")
        try:
            organization_id = int(raw_organization_id)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            ) from None

        from app.core.authz import (
            AuthorizationForbidden,
            AuthorizationNotFound,
            authorize_roles,
        )

        try:
            context = authorize_roles(
                database, current_user, organization_id, accepted_roles
            )
        except (AuthorizationForbidden, AuthorizationNotFound):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            ) from None
        return context.membership

    return dependency
