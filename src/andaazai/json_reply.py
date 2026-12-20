"""Tolerant JSON extraction for LLM replies (shared by the Gemini and Bedrock paths).

Models sometimes wrap JSON in prose or code fences, or return a bare list where the schema wants
an object with one list field (e.g. `[ {moment}, ... ]` instead of `{"moments": [ ... ]}`).
These helpers accept those shapes and still refuse to guess when the shape is ambiguous.
"""

import json
import typing
from typing import Any, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def extract_json_value(text: str) -> Any:
    """Return the first decodable JSON object or list in `text`, skipping prose and fences."""
    decoder = json.JSONDecoder()
    # Try each "{" / "[" in order: a stray bracket in leading prose must not hide the real JSON.
    for pos in (i for i, ch in enumerate(text) if ch in "{["):
        try:
            value, _ = decoder.raw_decode(text[pos:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, (dict, list)):
            return value
    raise ValueError("no JSON object or list found in model reply")


def extract_json_object(text: str) -> dict:
    """Return the first JSON object; a list is accepted if it contains an object."""
    value = extract_json_value(text)
    if isinstance(value, list):
        first = next((item for item in value if isinstance(item, dict)), None)
        if first is None:
            raise ValueError("model reply was a list with no JSON object in it")
        return first
    return value


def _list_fields(model_cls: type[BaseModel]) -> list[str]:
    return [
        name
        for name, field in model_cls.model_fields.items()
        if typing.get_origin(field.annotation) is list
    ]


def coerce_to_model(model_cls: type[T], text: str) -> T:
    """Parse a reply into `model_cls`, wrapping a bare list into the schema's single list field."""
    value = extract_json_value(text)
    if isinstance(value, list):
        fields = _list_fields(model_cls)
        if len(fields) != 1:
            raise ValueError(
                f"model returned a list but {model_cls.__name__} has {len(fields)} list fields"
            )
        value = {fields[0]: value}
    return model_cls.model_validate(value)
