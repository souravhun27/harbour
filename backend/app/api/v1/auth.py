import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.rate_limit import rate_limiter
from app.core.security import JWTConfigurationError, create_access_token, hash_password, verify_password
from app.db.models import User
from app.db.session import get_db
from app.core.config import settings
from app.db.enums import MembershipStatus
from app.schemas.auth import (
    ChangePasswordRequest,
    HQCodeStep,
    HQPasswordStep,
    ForgotPasswordRequest,
    GenericMessageResponse,
    LoginRequest,
    LoginResponse,
    OrganizationMembershipProfile,
    RegisterRequest,
    RegisteredOrganization,
    RegisterResponse,
    ResetPasswordRequest,
    UserProfile,
)
from app.services.auth import (
    PasswordResetError,
    RegistrationConflict,
    authenticate_user,
    register_user,
    request_password_reset,
    reset_password_with_token,
)
from app.services.email import EmailDeliveryError
from app.services.platform_admin import setting_value

logger = logging.getLogger("harbour.auth.api")

router = APIRouter()


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=900, scope="register"))],
)
def register(
    request: RegisterRequest,
    database: Session = Depends(get_db),
) -> RegisterResponse:
    registration_enabled = setting_value(database, "registration_enabled")
    database.rollback()
    if not registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is currently disabled",
        )
    try:
        user, organization, membership = register_user(database, request)
    except RegistrationConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Registration could not be completed with those details",
        ) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from None
    return RegisterResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        organization=RegisteredOrganization(
            id=organization.id,
            name=organization.name,
            role=membership.role,
            status=membership.status,
        ),
    )


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limiter(max_requests=15, window_seconds=300, scope="login"))],
)
def login(
    request: LoginRequest,
    database: Session = Depends(get_db),
) -> LoginResponse:
    user = authenticate_user(database, request.email, request.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if (
        settings.hq_two_factor_required
        and user.is_platform_admin
        and not any(m.status == MembershipStatus.ACTIVE for m in user.memberships)
    ):
        # HQ accounts have their own door with a second step.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Harbour HQ accounts sign in at /hq.",
        )
    try:
        token, expires_in = create_access_token(
            user.id, getattr(user, "token_version", 1)
        )
    except JWTConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        ) from None
    return LoginResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserProfile)
def current_profile(
    current_user: User = Depends(get_current_user),
) -> UserProfile:
    return UserProfile(
        id=current_user.id,
        full_name=current_user.full_name,
        email=current_user.email,
        is_active=current_user.is_active,
        is_platform_admin=current_user.is_platform_admin,
        hq_session=bool(getattr(current_user, "hq_session", False)),
        memberships=[
            OrganizationMembershipProfile(
                organization_id=membership.organization.id,
                organization_name=membership.organization.name,
                organization_slug=membership.organization.slug,
                role=membership.role,
                status=membership.status,
            )
            for membership in current_user.memberships
        ],
    )


# ------------------------------------------------------------- Harbour HQ door
@router.post(
    "/hq/login",
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=900, scope="hq_login", always=True))],
)
def hq_password_step(request: HQPasswordStep, database: Session = Depends(get_db)) -> dict:
    from app.services import hq_auth

    try:
        return hq_auth.password_step(database, request.email, request.password)
    except hq_auth.HQSignInFailed as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, exc.message) from None
    except JWTConfigurationError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication is not configured") from None


@router.post(
    "/hq/verify",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=900, scope="hq_verify", always=True))],
)
def hq_code_step(request: HQCodeStep, database: Session = Depends(get_db)) -> LoginResponse:
    from app.services import hq_auth

    try:
        result = hq_auth.code_step(database, request.challenge, request.code)
    except hq_auth.HQSignInFailed as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, exc.message) from None
    except JWTConfigurationError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication is not configured") from None
    return LoginResponse(access_token=result["access_token"], expires_in=result["expires_in"])


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> Response:
    # Invalidate all active tokens for this user by bumping token_version
    current_user.token_version = getattr(current_user, "token_version", 1) + 1
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/forgot-password",
    response_model=GenericMessageResponse,
    dependencies=[Depends(rate_limiter(max_requests=5, window_seconds=900, scope="forgot_password"))],
)
def forgot_password(
    request: ForgotPasswordRequest,
    database: Session = Depends(get_db),
) -> GenericMessageResponse:
    try:
        request_password_reset(database, request.email)
    except EmailDeliveryError as exc:
        logger.error("Password reset email delivery failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send password reset email at this time. Please try again later.",
        ) from None

    # Always return a generic message to prevent email enumeration
    return GenericMessageResponse(
        message="If that email address is registered, instructions to reset your password have been sent."
    )


@router.post(
    "/reset-password",
    response_model=GenericMessageResponse,
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=900, scope="reset_password"))],
)
def reset_password(
    request: ResetPasswordRequest,
    database: Session = Depends(get_db),
) -> GenericMessageResponse:
    try:
        reset_password_with_token(database, request.token, request.password)
    except PasswordResetError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from None

    return GenericMessageResponse(
        message="Your password has been successfully reset. You may now sign in with your new password."
    )


@router.post(
    "/change-password",
    response_model=LoginResponse,
    dependencies=[Depends(rate_limiter(max_requests=10, window_seconds=300, scope="change_password", always=True))],
)
def change_password(
    request: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    database: Session = Depends(get_db),
) -> LoginResponse:
    """Change your password while signed in.

    Other devices are signed out (their tokens stop working); this device gets
    a fresh token so the person stays signed in here.
    """
    if not verify_password(current_user.password_hash, request.current_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your current password is incorrect.")
    if request.new_password == request.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a password you haven't used here.")
    current_user.password_hash = hash_password(request.new_password)
    current_user.token_version = getattr(current_user, "token_version", 1) + 1
    database.commit()
    try:
        token, expires_in = create_access_token(current_user.id, current_user.token_version)
    except JWTConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        ) from None
    return LoginResponse(access_token=token, expires_in=expires_in)
