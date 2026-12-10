"""Each JSON call site keeps the bytes and refusals it had while it ran on orjson 3.13.

The expected values were recorded by running the same probes against fake_winreg 1.11.0 on orjson:
snapshot files from ``JsonBackend.save`` and ``export_json`` (two-space indent, UTF-8 text, the
64-bit and surrogate refusals), the SQLite value column (compact JSON), snapshot files read back by
``JsonBackend`` and ``import_json`` (a byte order mark and ``NaN`` refused, an integer past 64 bits
read as a float), and ``--set`` values (``NaN`` and ``1e400`` kept as text). Only the exception
class and the wording of a read refusal differ, as the codec's module docstring states.

Non-ASCII characters are built with chr() so the source stays ASCII.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import TYPE_CHECKING

import pytest

from fake_winreg.adapters.config.overrides import coerce_value
from fake_winreg.adapters.persistence.json_backend import JsonBackend
from fake_winreg.adapters.persistence.json_io import export_json, import_json
from fake_winreg.adapters.persistence.sqlite_backend import SqliteBackend
from fake_winreg.domain.api import get_backend, use_backend
from fake_winreg.domain.constants import HKEY_LOCAL_MACHINE, REG_BINARY, REG_MULTI_SZ, REG_QWORD, REG_SZ
from fake_winreg.domain.memory_backend import InMemoryBackend

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fake_winreg.domain.types import RegData

#: "cafe" with an e-acute, as text and as its UTF-8 bytes.
_CAFE = "caf" + chr(0xE9)
_CAFE_UTF8 = _CAFE.encode("utf-8")

#: A str holding the lone surrogate os.fsdecode gives an undecodable byte; SetValueEx accepts it.
_SURROGATE_TEXT = "a" + chr(0xDCFF)


def _exactly(message: str) -> str:
    """A ``pytest.raises`` pattern matching ``message`` and nothing more."""
    return f"^{re.escape(message)}$"


@pytest.fixture()
def _fresh_memory_backend() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    """Install a fresh InMemoryBackend and restore the previous one afterwards."""
    original = get_backend()
    use_backend(InMemoryBackend())
    yield
    use_backend(original)


def _saved_snapshot(path: Path, value: RegData, value_type: int) -> bytes:
    """Save a JsonBackend holding one value under HKLM\\SOFTWARE\\T and return the file's bytes."""
    backend = JsonBackend(path)
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")
    backend.set_value(key, "v", value, value_type)
    backend.save()
    return path.read_bytes()


# ---------------------------------------------------------------------------
# Writing snapshot files: JsonBackend.save and export_json
# ---------------------------------------------------------------------------


@pytest.mark.os_agnostic
def test_save_writes_two_space_indented_utf8(tmp_path: Path) -> None:
    raw = _saved_snapshot(tmp_path / "s.json", _CAFE, REG_SZ)

    assert raw.startswith(b'{\n  "hives": {\n    "')
    assert b'                  "data": "' + _CAFE_UTF8 + b'",\n' in raw
    assert b"\\u00e9" not in raw
    assert not raw.endswith(b"\n")


@pytest.mark.os_agnostic
def test_save_writes_the_largest_qword(tmp_path: Path) -> None:
    raw = _saved_snapshot(tmp_path / "s.json", 2**64 - 1, REG_QWORD)

    assert b'"data": 18446744073709551615,' in raw


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("value", "value_type", "message"),
    [
        (2**70, REG_QWORD, "Integer exceeds 64-bit range"),
        (-(2**63) - 1, REG_QWORD, "Integer exceeds 64-bit range"),
        (_SURROGATE_TEXT, REG_SZ, "str is not valid UTF-8: surrogates not allowed"),
    ],
    ids=["above-64-bit", "below-64-bit", "lone-surrogate"],
)
def test_save_refuses_what_orjson_refused_as_a_type_error(
    tmp_path: Path, value: RegData, value_type: int, message: str
) -> None:
    with pytest.raises(TypeError, match=_exactly(message)):
        _saved_snapshot(tmp_path / "s.json", value, value_type)


@pytest.mark.os_agnostic
@pytest.mark.usefixtures("_fresh_memory_backend")
def test_export_writes_two_space_indented_utf8(tmp_path: Path) -> None:
    backend = get_backend()
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")
    backend.set_value(key, "v", _CAFE, REG_SZ)
    path = tmp_path / "export.json"

    export_json(path)

    raw = path.read_bytes()
    assert raw.startswith(b'{\n  "hives": {\n    "')
    assert b'"data": "' + _CAFE_UTF8 + b'",\n' in raw
    assert b"\\u00e9" not in raw


@pytest.mark.os_agnostic
@pytest.mark.usefixtures("_fresh_memory_backend")
def test_export_refuses_an_integer_past_64_bits(tmp_path: Path) -> None:
    backend = get_backend()
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")
    backend.set_value(key, "v", 2**64, REG_QWORD)

    with pytest.raises(TypeError, match=_exactly("Integer exceeds 64-bit range")):
        export_json(tmp_path / "export.json")


# ---------------------------------------------------------------------------
# Reading snapshot files: JsonBackend and import_json
# ---------------------------------------------------------------------------

_BIG_INT_SNAPSHOT = (
    b'{"hives": {"HKEY_LOCAL_MACHINE": {"values": {"v": {"data": 18446744073709551616, "type": 11}}, "keys": {}}}}'
)


@pytest.mark.os_agnostic
def test_loading_reads_an_integer_past_64_bits_as_a_float(tmp_path: Path) -> None:
    path = tmp_path / "big.json"
    path.write_bytes(_BIG_INT_SNAPSHOT)

    backend = JsonBackend(path)

    assert backend.get_value(backend.get_hive(HKEY_LOCAL_MACHINE), "v").value == "1.8446744073709552e+19"


@pytest.mark.os_agnostic
def test_loading_reads_utf8_text(tmp_path: Path) -> None:
    path = tmp_path / "utf8.json"
    path.write_bytes(
        b'{"hives": {"HKEY_LOCAL_MACHINE": {"values": {"v": {"data": "' + _CAFE_UTF8 + b'", "type": 1}}, "keys": {}}}}'
    )

    backend = JsonBackend(path)

    assert backend.get_value(backend.get_hive(HKEY_LOCAL_MACHINE), "v").value == _CAFE


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    "content",
    [b'\xef\xbb\xbf{"hives": {}}', b'{"hives": NaN}', '{"hives": {}}'.encode("utf-16")],
    ids=["utf8-bom", "nan", "utf16"],
)
def test_loading_refuses_what_orjson_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(content)

    with pytest.raises(json.JSONDecodeError):
        JsonBackend(path)


@pytest.mark.os_agnostic
@pytest.mark.usefixtures("_fresh_memory_backend")
def test_import_reads_an_integer_past_64_bits_as_a_float(tmp_path: Path) -> None:
    path = tmp_path / "big.json"
    path.write_bytes(_BIG_INT_SNAPSHOT)

    import_json(path)

    backend = get_backend()
    assert backend.get_value(backend.get_hive(HKEY_LOCAL_MACHINE), "v").value == "1.8446744073709552e+19"


@pytest.mark.os_agnostic
@pytest.mark.usefixtures("_fresh_memory_backend")
@pytest.mark.parametrize("content", [b'\xef\xbb\xbf{"hives": {}}', b'{"hives": NaN}'], ids=["utf8-bom", "nan"])
def test_import_refuses_what_orjson_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(content)

    with pytest.raises(json.JSONDecodeError):
        import_json(path)


# ---------------------------------------------------------------------------
# The SQLite value column
# ---------------------------------------------------------------------------


@pytest.mark.os_agnostic
def test_sqlite_stores_compact_utf8_json(tmp_path: Path) -> None:
    db_path = tmp_path / "r.db"
    backend = SqliteBackend(db_path)
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")
    backend.set_value(key, "a", _CAFE + "\n", REG_SZ)
    backend.set_value(key, "b", bytes([0, 255]), REG_BINARY)
    backend.set_value(key, "c", ["x", "y"], REG_MULTI_SZ)
    backend.set_value(key, "e", 2**64 - 1, REG_QWORD)

    with sqlite3.connect(db_path) as conn:
        stored = dict(conn.execute("SELECT value_name, data FROM registry_values").fetchall())

    assert stored == {
        "a": '"' + _CAFE + '\\n"',
        "b": '{"_base64":"AP8="}',
        "c": '["x","y"]',
        "e": "18446744073709551615",
    }


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("value", "value_type", "message"),
    [
        (2**70, REG_QWORD, "Integer exceeds 64-bit range"),
        (_SURROGATE_TEXT, REG_SZ, "str is not valid UTF-8: surrogates not allowed"),
    ],
    ids=["above-64-bit", "lone-surrogate"],
)
def test_sqlite_refuses_what_orjson_refused_as_a_type_error(
    tmp_path: Path, value: RegData, value_type: int, message: str
) -> None:
    backend = SqliteBackend(tmp_path / "r.db")
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")

    with pytest.raises(TypeError, match=_exactly(message)):
        backend.set_value(key, "v", value, value_type)


@pytest.mark.os_agnostic
def test_sqlite_reads_an_integer_past_64_bits_as_a_float(tmp_path: Path) -> None:
    db_path = tmp_path / "r.db"
    backend = SqliteBackend(db_path)
    key = backend.create_key(backend.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")
    backend.set_value(key, "e", 1, REG_QWORD)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE registry_values SET data = '18446744073709551616' WHERE value_name = 'e'")

    reopened = SqliteBackend(db_path)
    reread = reopened.get_key(reopened.get_hive(HKEY_LOCAL_MACHINE), "SOFTWARE\\T")

    assert reopened.get_value(reread, "e").value == "1.8446744073709552e+19"


# ---------------------------------------------------------------------------
# --set values
# ---------------------------------------------------------------------------


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1e400", "1e400"),
        ("NaN", "NaN"),
        ("Infinity", "Infinity"),
        ('"\\ud800"', '"\\ud800"'),
        ("18446744073709551616", 1.8446744073709552e19),
        ("1e-7", 1e-07),
        ('"caf\\u00e9"', _CAFE),
    ],
    ids=["too-large", "nan", "infinity", "lone-surrogate", "past-64-bit", "small-float", "escape"],
)
def test_set_values_are_coerced_as_on_orjson(raw: str, expected: object) -> None:
    assert coerce_value(raw) == expected
