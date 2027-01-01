"""The API's documented shape: what the frontend expects, and what /docs says."""

import re
from pathlib import Path
from typing import Any

import pytest

from app.main import app

SCHEMA: dict[str, Any] = app.openapi()
MODELS: dict[str, Any] = SCHEMA["components"]["schemas"]
OPERATIONS = {
    f"{method.upper()} {path.removeprefix('/api/v1')}": operation
    for path, methods in SCHEMA["paths"].items()
    for method, operation in methods.items()
}
PUBLIC = {"GET /health", "GET /health/ready", "POST /auth/register", "POST /auth/login", "GET /judge-personas"}

TYPES = (Path(__file__).parents[3] / "frontend/src/types/api.ts").read_text(encoding="utf-8")
INTERFACES: dict[str, str] = dict(re.findall(r"^export interface (\w+) \{\n(.*?)^\}", TYPES, re.M | re.S))
ENUMS = ("Difficulty", "SimulationStatus", "SimulationPhase", "DealStatus", "DealDecision")


def _fields(body: str) -> dict[str, bool]:
    """Name to whether it is required."""
    return {name: not mark for name, mark in re.findall(r"^  (\w+)(\??):", body, re.M)}


@pytest.mark.parametrize("name", [n for n in INTERFACES if n in MODELS])
def test_frontend_types_match_the_backend(name: str) -> None:
    model = MODELS[name]
    fields = _fields(INTERFACES[name])
    if name.endswith("Request") or name == "PitchCreate":
        # The frontend may leave out optional fields, never a required one.
        assert set(fields) <= set(model["properties"])
        assert set(model["required"]) <= {field for field, required in fields.items() if required}
    else:
        assert set(fields) == set(model["properties"])


def test_every_frontend_interface_is_checked() -> None:
    # The dimensions are free-form JSON in the schema, and terms have an
    # input and an output version there. SimulationRead is used by no route.
    assert set(INTERFACES) - set(MODELS) <= {"CriterionResult", "DealTerms", "SimulationRead"}


@pytest.mark.parametrize("name", ENUMS)
def test_frontend_enums_match_the_backend(name: str) -> None:
    match = re.search(rf"^export type {name} =\n?((?:.*\n)+?)(?=\n|export)", TYPES, re.M)
    assert match
    assert set(re.findall(r"'(\w+)'", match[1])) == set(MODELS[name]["enum"])


def test_frontend_limits_match_the_backend() -> None:
    limits = dict(re.findall(r"^export const (MAX_\w+) = (\d+)", TYPES, re.M))
    answer = MODELS["AnswerActionRequest"]["properties"]["answer"]
    name = MODELS["PitchCreate"]["properties"]["startup_name"]
    assert int(limits["MAX_MESSAGE_CHARS"]) == answer["maxLength"]
    assert int(limits["MAX_NAME_CHARS"]) == name["maxLength"]


@pytest.mark.parametrize("name", OPERATIONS)
def test_every_operation_is_documented(name: str) -> None:
    operation = OPERATIONS[name]
    assert operation["tags"] and operation["summary"]
    assert ("security" in operation) == (name not in PUBLIC)
    assert ("401" in operation["responses"]) == (name not in PUBLIC or name == "POST /auth/login")
    assert ("404" in operation["responses"]) == ("{" in name or name == "POST /simulations")
    success = next(r for code, r in operation["responses"].items() if code.startswith("2"))
    assert success["content"]["application/json"]["schema"]


def test_api_reference_lists_exactly_the_real_endpoints() -> None:
    docs = Path(__file__).parents[3] / "docs/architecture/API_REFERENCE.md"
    listed = re.findall(r"^\| (GET|POST|PATCH|PUT|DELETE) \| `([^`]+)`", docs.read_text("utf-8"), re.M)
    assert sorted(f"{method} {path}" for method, path in listed) == sorted(OPERATIONS)
