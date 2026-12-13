"""JSON text for the persistence adapters, read and written with pydantic-core.

pydantic-core parses and writes in Rust and ships free-threaded wheels, so every interpreter,
3.14t and 3.15t included, stores a registry the same way. Its own nesting limits are platform
dependent (measured with pydantic-core 2.50.5: about 200 levels to read; 98 levels to write on
Windows, 254 on Linux), and a registry tree nests two JSON levels per key, so a deep tree can pass
them. A document past them is read or written by the standard library's ``json`` instead, in the
same layout: compact, or indented by two spaces with ``": "`` between a key and its value.

Contents:
    * :func:`loads` - read one JSON document.
    * :func:`dumps` - write a value as UTF-8 JSON bytes.
"""

from __future__ import annotations

import json
from typing import Final

import pydantic_core

__all__ = ["dumps", "loads"]

#: How a pydantic-core parse error that stopped at its own nesting limit begins.
_TOO_DEEP_TO_READ: Final[str] = "recursion limit exceeded"
#: What a pydantic-core write error says when the value nests past its own limit.
_TOO_DEEP_TO_WRITE: Final[str] = "Maximum serialization depth exceeded"


def loads(raw: bytes | str) -> object:
    """Read one JSON document.

    Raises:
        ValueError: For text that is not JSON.

    Examples:
        >>> loads(b'{"hives": {}}')
        {'hives': {}}
    """
    try:
        return pydantic_core.from_json(raw)
    except ValueError as error:
        if not str(error).startswith(_TOO_DEEP_TO_READ):
            raise
        return json.loads(raw)


def dumps(value: object, *, indent: bool = False) -> bytes:
    """Return *value* as UTF-8 JSON, compact or indented by two spaces.

    Raises:
        ValueError: For a value JSON has no form for, or text holding a lone surrogate.

    Examples:
        >>> dumps({"a": [1, "b"]})
        b'{"a":[1,"b"]}'
        >>> print(dumps({"a": [1]}, indent=True).decode())
        {
          "a": [
            1
          ]
        }
    """
    try:
        return pydantic_core.to_json(value, indent=2 if indent else None)
    except pydantic_core.PydanticSerializationError as error:
        if _TOO_DEEP_TO_WRITE not in str(error):
            raise ValueError(str(error)) from error
    separators = None if indent else (",", ":")
    text = json.dumps(value, ensure_ascii=False, indent=2 if indent else None, separators=separators)
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError(str(error)) from error
