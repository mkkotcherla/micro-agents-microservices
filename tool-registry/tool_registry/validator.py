"""JSON Schema validation for tool invocation parameters."""

from __future__ import annotations

from typing import Any

import jsonschema
from fastapi import HTTPException

__all__ = ["validate_tool_params"]


def validate_tool_params(params: dict[str, Any], schema: dict[str, Any]) -> None:
    """Validate params against the tool's JSON Schema; raise HTTP 422 on failure."""
    try:
        jsonschema.validate(instance=params, schema=schema)
    except jsonschema.ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Tool parameter validation failed: {exc.message}",
        ) from exc
    except jsonschema.SchemaError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Tool schema is malformed: {exc.message}",
        ) from exc
