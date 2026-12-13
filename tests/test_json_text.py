"""The persistence layer's JSON text: pydantic-core, with a stdlib fallback past its nesting limits."""

from __future__ import annotations

import json

import pytest

from fake_winreg.adapters.persistence import json_text

# Deeper than pydantic-core reads (about 200) and writes (98 on Windows, 254 on Linux).
_DEEP = 300


def _nested(depth: int) -> object:
    value: object = 1
    for _ in range(depth):
        value = {"k": [value]}
    return value


@pytest.mark.os_agnostic
def test_a_document_nested_past_pydantic_cores_limits_round_trips() -> None:
    value = _nested(_DEEP)
    assert json_text.loads(json_text.dumps(value)) == value
    assert json_text.loads(json_text.dumps(value, indent=True)) == value


@pytest.mark.os_agnostic
def test_the_fallback_writes_the_same_layout_as_pydantic_core() -> None:
    shallow = {"a": [1, chr(0x00E9), None, True], "b": {"c": "x"}}
    assert json_text.dumps(shallow) == json.dumps(shallow, ensure_ascii=False, separators=(",", ":")).encode()
    assert json_text.dumps(shallow, indent=True) == json.dumps(shallow, ensure_ascii=False, indent=2).encode()


@pytest.mark.os_agnostic
def test_text_that_is_not_json_raises_value_error() -> None:
    with pytest.raises(ValueError):
        json_text.loads(b"{not json")


@pytest.mark.os_agnostic
def test_a_value_json_has_no_form_for_raises_value_error() -> None:
    with pytest.raises(ValueError):
        json_text.dumps({"a": object()})


@pytest.mark.os_agnostic
def test_a_deep_value_with_a_lone_surrogate_raises_value_error() -> None:
    with pytest.raises(ValueError):
        json_text.dumps({"k": [_nested(_DEEP), "\ud800"]})
