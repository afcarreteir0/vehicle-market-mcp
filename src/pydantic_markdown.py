from __future__ import annotations

from typing import Any, Type

from pydantic import BaseModel


def _format_value(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value) or "-"
    return str(value)


def _format_item(name: str, value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        if not value:
            return [f"- {name}: -"]
        items = [f"- {name}:"]
        items.extend(f"- {item}" for item in value)
        return items
    return [f"- {name}: {_format_value(value)}"]


def to_markdown(model: BaseModel | Type[BaseModel]) -> str:
    """Convert a Pydantic BaseModel into a structured markdown list."""
    model_instance: BaseModel
    if isinstance(model, type):
        if hasattr(model, "model_construct"):
            model_instance = model.model_construct()
        else:
            model_instance = model.construct()
    else:
        model_instance = model

    if hasattr(model_instance, "model_dump"):
        data = model_instance.model_dump()
    else:
        data = model_instance.dict()

    lines = []
    for name, value in data.items():
        lines.extend(_format_item(name, value))
    return "\n".join(lines)
