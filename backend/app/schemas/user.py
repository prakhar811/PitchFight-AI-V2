"""User request/response schemas.

password_hash must never appear in a response schema — UserRead exposes
only durable, non-sensitive identity fields.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

from app.schemas.common import Storable


class UserCreate(BaseModel):
    email: EmailStr
    # The upper limit only stops hashing from being used to waste CPU.
    password: Annotated[str, StringConstraints(min_length=8, max_length=128), Storable]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    created_at: datetime
    updated_at: datetime
