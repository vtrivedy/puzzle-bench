"""Tool output independent of a model provider or transport."""

import base64
from dataclasses import dataclass, field
import json
import math


def parse_json(raw):
    """Reject duplicate keys and non-finite numbers at every JSON boundary."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def finite(value):
        raise ValueError("Non-finite JSON number: " + value)

    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError('Non-finite JSON number')
        return result
    return json.loads(raw, object_pairs_hook=unique, parse_constant=finite, parse_float=finite_float)


def text(value):
    return {"type": "text", "text": json.dumps(value, ensure_ascii=False)}


@dataclass
class ToolResult:
    content: list[dict] = field(default_factory=list)
    is_error: bool = False
    event_id: int | None = None
    done: bool = False

    @classmethod
    def error(cls, message):
        return cls([text({"error": message})], is_error=True)


def responses_content(result):
    """The Responses adapter; PNG bytes and view receipts remain unchanged."""
    return [
        {"type": "input_text", "text": part["text"]} if part["type"] == "text" else
        {"type": "input_image", "detail": "original",
         "image_url": "data:image/png;base64," + part["data"]}
        for part in result.content
    ]


def responses_tools(tools):
    return [{"type": "function", "name": tool["name"],
             "description": tool["description"], "parameters": tool["inputSchema"],
             "strict": False} for tool in tools]


def image_bytes(part):
    return base64.b64decode(part["data"], validate=True)
