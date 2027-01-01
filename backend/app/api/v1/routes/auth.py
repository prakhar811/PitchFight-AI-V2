"""Auth API routes: register, login, me."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_address, get_current_user, get_rate_limiter
from app.api.openapi import RATE_LIMITED, UNAUTHORIZED
from app.core.config import settings
from app.core.rate_limit import Limit, RateLimiter
from app.core.security import create_access_token
from app.database.postgres import get_db
from app.models import User
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.common import ErrorResponse
from app.schemas.user import UserCreate, UserRead
from app.services.auth_service import (
    AuthService,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    normalize_email,
)

router = APIRouter()

LOGIN_WINDOW = 15 * 60


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses=RATE_LIMITED
    | {409: {"model": ErrorResponse, "description": "The email is already registered."}},
)
async def register(
    payload: UserCreate,
    session: AsyncSession = Depends(get_db),
    limiter: RateLimiter = Depends(get_rate_limiter),
    source: str = Depends(get_client_address),
) -> User:
    await limiter.check(Limit("register", settings.REGISTER_LIMIT_PER_SOURCE, 3600), source)
    try:
        return await AuthService(session).register_user(
            email=payload.email, password=payload.password
        )
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is already registered"
        ) from None


@router.post(
    "/login",
    response_model=TokenResponse,
    responses=RATE_LIMITED
    | {401: {"model": ErrorResponse, "description": "Wrong email or password."}},
)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db),
    limiter: RateLimiter = Depends(get_rate_limiter),
    source: str = Depends(get_client_address),
) -> TokenResponse:
    """Returns the access token to send as `Authorization: Bearer <token>`."""
    account = normalize_email(payload.email)
    # Three limits: guessing one password from one place, trying many accounts
    # from one place, and guessing one password from many places. The last is
    # high, because anybody can use it up and lock the owner out.
    guesses = Limit("login", settings.LOGIN_LIMIT_PER_ACCOUNT_AND_SOURCE, LOGIN_WINDOW)
    await limiter.check(Limit("login_source", settings.LOGIN_LIMIT_PER_SOURCE, LOGIN_WINDOW), source)
    await limiter.check(guesses, f"{account}|{source}")
    await limiter.check(
        Limit("login_account", settings.LOGIN_LIMIT_PER_ACCOUNT, LOGIN_WINDOW), account
    )
    try:
        user = await AuthService(session).authenticate_user(
            email=payload.email, password=payload.password
        )
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    await limiter.forget(guesses, f"{account}|{source}")
    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/me", response_model=UserRead, responses=UNAUTHORIZED)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
