"""Auth request/response schemas not already covered by UserCreate/UserRead."""

from typing import Annotated

from pydantic import BaseModel, EmailStr, StringConstraints

from app.schemas.common import Storable


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=1024), Storable]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
