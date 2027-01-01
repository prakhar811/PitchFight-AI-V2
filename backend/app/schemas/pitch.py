"""Pitch request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.common import OptionalText, RequiredName, RequiredText


class PitchCreate(BaseModel):
    """Blank optional fields are saved as null."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "startup_name": "StudyPlanner AI",
                    "problem": "Students plan too late and cram.",
                    "target_users": "College students",
                    "solution": "A planner that adapts to missed sessions.",
                    "ask": "$25k for 4%",
                }
            ]
        }
    )

    startup_name: RequiredName
    problem: RequiredText
    target_users: RequiredText
    solution: RequiredText
    why_ai: OptionalText = None
    traction: OptionalText = None
    competitors: OptionalText = None
    ask: OptionalText = None


class PitchUpdate(BaseModel):
    """Only the fields sent are changed. Required ones can't be cleared."""

    startup_name: RequiredName | None = None
    problem: RequiredText | None = None
    target_users: RequiredText | None = None
    solution: RequiredText | None = None
    why_ai: OptionalText = None
    traction: OptionalText = None
    competitors: OptionalText = None
    ask: OptionalText = None

    @field_validator("startup_name", "problem", "target_users", "solution", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        # Runs only for fields that were sent, so leaving one out is still fine.
        if value is None:
            raise ValueError("must not be null")
        return value


class PitchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    startup_name: str
    problem: str
    target_users: str
    solution: str
    why_ai: str | None
    traction: str | None
    competitors: str | None
    ask: str | None
    created_at: datetime
    updated_at: datetime
