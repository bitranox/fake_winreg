"""A --set value holding a byte that is not valid UTF-8 stays text instead of crashing the CLI.

On POSIX such an argv byte reaches Python as a lone surrogate (surrogateescape).
"""

from __future__ import annotations

import pytest

from fake_winreg.adapters.config.overrides import coerce_value


@pytest.mark.os_agnostic
def test_a_value_holding_a_lone_surrogate_stays_text() -> None:
    raw = "a" + chr(0xDCFF) + "b"
    assert coerce_value(raw) == raw
