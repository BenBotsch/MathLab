"""Schema breaks in the OpenAPI compatibility check (F-14.20)."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from mathlab.api.openapi import breaking_changes, current

BEFORE_F14_19 = Path(__file__).parent / "fixtures" / "openapi" / "openapi-v1-before-f14.19.json"
PATH = "/items/{id}"
WHERE = f"POST {PATH}"


def document() -> dict[str, Any]:
    """A small document whose request and response bodies point at components via ``$ref``."""
    return {
        "openapi": "3.1.0",
        "paths": {
            PATH: {
                "post": {
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ItemRequest"}
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Item"}
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {
            "schemas": {
                "ItemRequest": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}, "size": {"type": "integer"}},
                    "required": ["name"],
                },
                "Item": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "count": {"type": "integer"},
                        "status": {"$ref": "#/components/schemas/Status"},
                        "owner": {
                            "anyOf": [{"$ref": "#/components/schemas/Owner"}, {"type": "null"}]
                        },
                        "tags": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["id", "count", "status", "owner", "tags"],
                },
                "Status": {"type": "string", "enum": ["OPEN", "DONE"]},
                "Owner": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
            }
        },
    }


def schemas(doc: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = doc["components"]["schemas"]
    return result


def remove_field(doc: dict[str, Any]) -> None:
    del schemas(doc)["Item"]["properties"]["count"]
    schemas(doc)["Item"]["required"].remove("count")


def make_optional(doc: dict[str, Any]) -> None:
    schemas(doc)["Item"]["required"].remove("count")


def change_type(doc: dict[str, Any]) -> None:
    schemas(doc)["Item"]["properties"]["count"] = {"type": "string"}


def remove_enum_value(doc: dict[str, Any]) -> None:
    schemas(doc)["Status"]["enum"] = ["OPEN"]


def new_required_request_field(doc: dict[str, Any]) -> None:
    schemas(doc)["ItemRequest"]["properties"]["color"] = {"type": "string"}
    schemas(doc)["ItemRequest"]["required"].append("color")


def remove_nested_field(doc: dict[str, Any]) -> None:
    del schemas(doc)["Owner"]["properties"]["name"]


def change_item_type(doc: dict[str, Any]) -> None:
    schemas(doc)["Item"]["properties"]["tags"]["items"] = {"type": "integer"}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (remove_field, f"removed response field count on {WHERE} 200"),
        (make_optional, f"response field no longer required count on {WHERE} 200"),
        (change_type, f"changed type integer -> string count on {WHERE} 200"),
        (remove_enum_value, f"removed enum value 'DONE' status on {WHERE} 200"),
        (new_required_request_field, f"new required request field color on {WHERE} request"),
        (remove_nested_field, f"removed response field owner.name on {WHERE} 200"),
        (change_item_type, f"changed type string -> integer tags[] on {WHERE} 200"),
    ],
)
def test_each_schema_break_is_reported_with_path_and_field(
    change: Callable[[dict[str, Any]], None], expected: str
) -> None:
    old = document()
    new = copy.deepcopy(old)
    change(new)
    assert breaking_changes(old, new) == [expected]


def test_additions_on_the_safe_side_are_not_reported() -> None:
    old = document()
    new = copy.deepcopy(old)
    schemas(new)["Item"]["properties"]["created"] = {"type": "string"}  # new response field
    schemas(new)["Item"]["required"].append("created")
    schemas(new)["ItemRequest"]["properties"]["note"] = {"type": "string"}  # new optional field
    schemas(new)["Status"]["enum"].append("ARCHIVED")  # new enum value in a response
    schemas(new)["ItemRequest"]["required"].remove("name")  # request field now optional
    assert breaking_changes(old, new) == []


def test_request_types_may_widen_but_not_narrow() -> None:
    old = document()
    widened = copy.deepcopy(old)
    schemas(widened)["ItemRequest"]["properties"]["size"] = {
        "anyOf": [{"type": "integer"}, {"type": "null"}]
    }
    assert breaking_changes(old, widened) == []
    assert breaking_changes(widened, old) == [
        f"changed type integer|null -> integer size on {WHERE} request"
    ]


def test_recursive_schemas_terminate() -> None:
    old = document()
    schemas(old)["Owner"]["properties"]["boss"] = {"$ref": "#/components/schemas/Owner"}
    new = copy.deepcopy(old)
    del schemas(new)["Owner"]["properties"]["name"]
    assert breaking_changes(old, new) == [
        f"removed response field owner.name on {WHERE} 200",
    ]


def test_current_document_is_compatible_with_itself() -> None:
    assert breaking_changes(current(), current()) == []


def test_document_before_f14_19_reports_the_removed_counters() -> None:
    old = json.loads(BEFORE_F14_19.read_text("utf-8"))
    assert breaking_changes(old, current()) == [
        "removed response field counters on GET /api/v1/runs/{run_id} 200"
    ]
