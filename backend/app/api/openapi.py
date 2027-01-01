"""What several routes document or accept in the same way."""

from typing import Annotated, Any

from fastapi import Query

from app.schemas.common import MAX_OFFSET, ErrorResponse

Offset = Annotated[int, Query(ge=0, le=MAX_OFFSET)]

Responses = dict[int | str, dict[str, Any]]


def _error(description: str) -> dict[str, Any]:
    return {"model": ErrorResponse, "description": description}


UNAUTHORIZED: Responses = {401: _error("The access token is missing, invalid or expired.")}
NOT_FOUND: Responses = {404: _error("It doesn't exist or belongs to someone else.")}
CONFLICT: Responses = {
    409: _error("Not possible in the current phase or round. Load the latest state.")
}
RATE_LIMITED: Responses = {
    429: _error("Too many requests. Wait for the seconds in `Retry-After`.")
}
AI_ERRORS: Responses = RATE_LIMITED | {
    502: _error("The AI judge gave an unusable reply. Try again."),
    503: _error(
        "The AI judge or a database is unavailable. `code` says which, for example "
        "`judge_starting` while the model loads. Try again after `Retry-After` seconds."
    ),
    504: _error("The AI judge took too long. Try again."),
}
