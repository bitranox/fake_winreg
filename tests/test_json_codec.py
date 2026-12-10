"""The stdlib JSON codec answers as orjson 3.13 did, rule by rule.

Each expected value below was recorded from orjson 3.13.0. fake_winreg's call sites write registry
snapshots (``JsonBackend.save``, ``export_json``) and the SQLite value column, and read snapshot
files and ``--set`` values; the codec is kept identical to the one in pwshpy, so its whole contract
is pinned here, plus the byte input those file readers hand it.

Non-ASCII and control characters are built with chr() and bytes([...]) so the source stays ASCII.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import json
import re
import sys
import uuid
from pathlib import PurePosixPath
from typing import NamedTuple

import pytest

from fake_winreg.adapters.json_codec import JsonEncodeError, dumps, loads

#: A backslash, as one byte.
_B = bytes([92])

#: The code point os.environ / os.fsdecode hold for the undecodable byte 0xFF.
_BAD = chr(0xDCFF)


def _exactly(message: str) -> str:
    """A ``pytest.raises`` pattern matching ``message`` and nothing more."""
    return f"^{re.escape(message)}$"


def _nested(levels: int, make: type[list[object]] | type[dict[str, object]]) -> object:
    value: object = 1
    for _ in range(levels):
        value = [value] if make is list else {"k": value}
    return value


# --- writing ---------------------------------------------------------------------------------------


@pytest.mark.os_agnostic
def test_output_is_compact_and_utf8_never_ascii_escaped() -> None:
    """No spaces after ``,`` / ``:``, and non-ASCII text as its UTF-8 bytes, not ``\\uXXXX``."""
    assert dumps({"a": [1, "caf" + chr(0xE9), True, None]}) == b'{"a":[1,"caf\xc3\xa9",true,null]}'


@pytest.mark.os_agnostic
def test_indent_is_two_spaces_with_empty_containers_kept_on_one_line() -> None:
    """What ``config --format json`` prints."""
    value: dict[str, list[object]] = {"a": [1, {}], "b": []}
    assert dumps(value, indent=True) == b'{\n  "a": [\n    1,\n    {}\n  ],\n  "b": []\n}'


@pytest.mark.os_agnostic
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
def test_a_float_that_is_not_finite_is_written_as_null(value: float) -> None:
    """A record's float field keeps NaN through ``model_dump(mode="json")``; JSON has no token for it."""
    assert dumps([value]) == b"[null]"


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1e-05, b"0.00001"),
        (-2.5e-05, b"-0.000025"),
        (4.9305051314766004e-05, b"0.000049305051314766004"),
        (1e-07, b"1e-7"),
        (4.9e-09, b"4.9e-9"),
        (0.0001, b"0.0001"),
        (1e-10, b"1e-10"),
        (1e16, b"1e+16"),
        (1e300, b"1e+300"),
        (0.1, b"0.1"),
        (-0.0, b"-0.0"),
    ],
)
def test_a_float_is_spelled_as_orjson_spells_it(value: float, expected: bytes) -> None:
    """The digits are ``repr``'s; exponents -5 to -9 are spelled without ``repr``'s zero padding."""
    assert dumps(value) == expected


@pytest.mark.os_agnostic
@pytest.mark.parametrize("value", [2**64 - 1, -(2**63)], ids=["u64-max", "i64-min"])
def test_an_integer_at_the_64_bit_bounds_is_written(value: int) -> None:
    assert dumps(value) == str(value).encode()


@pytest.mark.os_agnostic
@pytest.mark.parametrize("value", [2**64, -(2**63) - 1], ids=["u64-max+1", "i64-min-1"])
def test_an_integer_outside_the_64_bit_range_is_refused(value: int) -> None:
    """stdlib json would write it; JSON readers that hold numbers as 64-bit values cannot."""
    with pytest.raises(JsonEncodeError, match=_exactly("Integer exceeds 64-bit range")):
        dumps({"v": value})


@pytest.mark.os_agnostic
def test_the_refusal_is_a_type_error() -> None:
    """Callers documented to catch ``TypeError`` keep catching it."""
    assert issubclass(JsonEncodeError, TypeError)


class _Key(str):
    pass


@pytest.mark.os_agnostic
@pytest.mark.parametrize("key", [1, None, _Key("k")], ids=["int", "none", "str-subclass"])
def test_a_key_that_is_not_exactly_str_is_refused(key: object) -> None:
    """stdlib json would write ``1`` / ``null`` as ``"1"`` / ``"null"``; orjson refused, and so does this."""
    with pytest.raises(JsonEncodeError, match=_exactly("Dict key must be str")):
        dumps({key: 1})


@pytest.mark.os_agnostic
@pytest.mark.parametrize("value", ["a" + _BAD, {"k" + _BAD: 1}], ids=["value", "key"])
def test_text_with_a_lone_surrogate_is_refused(value: object) -> None:
    """The refusal ``record_json`` catches to write U+FFFD and name the field."""
    with pytest.raises(JsonEncodeError, match=_exactly("str is not valid UTF-8: surrogates not allowed")):
        dumps(value)


@pytest.mark.os_agnostic
def test_control_characters_are_escaped_as_orjson_escapes_them() -> None:
    """Short escapes where JSON has one, ``\\u00XX`` for the rest below 0x20; DEL and ``/`` as they are."""
    text = chr(0) + chr(8) + chr(9) + chr(10) + chr(31) + chr(0x7F) + '/"' + chr(92)
    expected = (
        b'"' + _B + b"u0000" + _B + b"b" + _B + b"t" + _B + b"n" + _B + b"u001f"
        + bytes([0x7F]) + b"/" + _B + b'"' + _B + _B + b'"'
    )  # fmt: skip
    assert dumps(text) == expected


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (dt.datetime(2024, 1, 2, 3, 4, 5, 6), b'"2024-01-02T03:04:05.000006"'),
        (dt.datetime(2024, 1, 2, tzinfo=dt.timezone.utc), b'"2024-01-02T00:00:00+00:00"'),
        (
            dt.datetime(2024, 1, 2, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))),
            b'"2024-01-02T00:00:00+05:30"',
        ),
        (dt.datetime(2024, 1, 2, tzinfo=dt.timezone(dt.timedelta(seconds=-3630))), b'"2024-01-02T00:00:00-01:01"'),
        (dt.datetime(2024, 1, 2, tzinfo=dt.timezone(dt.timedelta(seconds=29))), b'"2024-01-02T00:00:00+00:00"'),
        (dt.date(2024, 2, 29), b'"2024-02-29"'),
        (dt.time(1, 2, 3, 4), b'"01:02:03.000004"'),
        (dt.time(1, 2), b'"01:02:00"'),
    ],
    ids=["naive", "utc", "plus-0530", "seconds-rounded-half-up", "seconds-rounded-down", "date", "time", "time-whole"],
)
def test_dates_and_times_are_written_natively(value: object, expected: bytes) -> None:
    """A TOML datetime in ``config --format json`` keeps its ``T``; ``default=str`` would write a space."""
    assert dumps(value, default=str) == expected


class _NoOffset(dt.tzinfo):
    """A zone whose offset is unknown: ``utcoffset`` answers None."""

    def utcoffset(self, moment: dt.datetime | None) -> dt.timedelta | None:
        return None


@pytest.mark.os_agnostic
def test_an_aware_datetime_with_no_offset_is_written_as_utc() -> None:
    assert dumps(dt.datetime(2024, 1, 2, tzinfo=_NoOffset())) == b'"2024-01-02T00:00:00+00:00"'


@pytest.mark.os_agnostic
def test_a_time_with_a_tzinfo_is_refused() -> None:
    with pytest.raises(JsonEncodeError, match=_exactly("datetime.time must not have tzinfo set")):
        dumps(dt.time(1, tzinfo=dt.timezone.utc), default=str)


class _Colour(enum.Enum):
    RED = "r"
    BAG = (1, 2)


class _Level(enum.IntEnum):
    HIGH = 3


@dataclasses.dataclass
class _Plain:
    a: int
    _hidden: int = 1

    def __post_init__(self) -> None:
        self.extra = "e"


@dataclasses.dataclass(slots=True)
class _Slotted:
    a: int
    b: str = "x"


@pytest.mark.os_agnostic
def test_uuid_enum_and_dataclass_are_written_natively() -> None:
    """Written with no ``default`` at all; ``default=str`` would write ``"_Colour.RED"`` and a repr."""
    value = [uuid.UUID(int=1), _Colour.RED, _Colour.BAG, _Level.HIGH, _Plain(1), _Slotted(2)]
    assert dumps(value) == (b'["00000000-0000-0000-0000-000000000001","r",[1,2],3,{"a":1,"extra":"e"},{"a":2,"b":"x"}]')


class _Pair(NamedTuple):
    a: int
    b: int


class _Ratio(float):
    pass


class _Moment(dt.datetime):
    pass


@pytest.mark.os_agnostic
def test_a_float_or_datetime_subclass_and_a_namedtuple_go_to_default() -> None:
    """orjson writes only the exact types natively; a subclass of ``str``/``int``/``list``/``dict`` it does write."""
    value = [_Pair(1, 2), _Ratio(1.5), _Moment(2024, 1, 2), _Key("s"), [1], {"k": 1}]
    assert dumps(value, default=str) == b'["_Pair(a=1, b=2)","1.5","2024-01-02 00:00:00","s",[1],{"k":1}]'


@pytest.mark.os_agnostic
def test_default_converts_an_unknown_type() -> None:
    """``emit_json`` writes a ``Path`` through ``default=str``."""
    assert dumps({"p": PurePosixPath("/opt/data"), "s": {1}}, default=str) == b'{"p":"/opt/data","s":"{1}"}'


@pytest.mark.os_agnostic
@pytest.mark.parametrize(("value", "name"), [(1j, "complex"), (dt.timedelta(1), "datetime.timedelta")])
def test_an_unknown_type_without_default_is_refused_by_its_type_name(value: object, name: str) -> None:
    with pytest.raises(JsonEncodeError, match=_exactly(f"Type is not JSON serializable: {name}")):
        dumps([value])


@pytest.mark.os_agnostic
def test_a_default_that_raises_is_the_cause_of_the_refusal() -> None:
    def refuse(_: object) -> object:
        raise ValueError("no")

    with pytest.raises(JsonEncodeError, match=_exactly("Type is not JSON serializable: complex")) as caught:
        dumps(1j, default=refuse)
    assert isinstance(caught.value.__cause__, ValueError)


class _Countdown:
    def __init__(self, left: int) -> None:
        self.left = left


def _step(value: object) -> object:
    assert isinstance(value, _Countdown)
    return _Countdown(value.left - 1) if value.left else "end"


@pytest.mark.os_agnostic
def test_a_default_chain_is_followed_for_255_calls_and_refused_past_them() -> None:
    assert dumps(_Countdown(254), default=_step) == b'"end"'  # 255 calls
    with pytest.raises(JsonEncodeError, match=_exactly("default serializer exceeds recursion limit")):
        dumps(_Countdown(255), default=_step)


@pytest.mark.os_agnostic
@pytest.mark.parametrize("make", [list, dict], ids=["list", "dict"])
def test_nesting_is_written_to_254_levels_and_refused_at_255(
    make: type[list[object]] | type[dict[str, object]],
) -> None:
    assert dumps(_nested(254, make)).count(b"1") == 1
    with pytest.raises(JsonEncodeError, match=_exactly("Recursion limit reached")):
        dumps(_nested(255, make))


# --- reading ---------------------------------------------------------------------------------------


@pytest.mark.os_agnostic
@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity", "[1, NaN]", "1e400", "-1e400", "[1e400]"])
def test_reading_refuses_what_is_not_a_finite_json_number(text: str) -> None:
    """stdlib json reads these as float('nan') / inf; JSON has no such value."""
    with pytest.raises(json.JSONDecodeError):
        loads(text)


@pytest.mark.os_agnostic
def test_reading_an_integer_of_thousands_of_digits_is_refused_as_json() -> None:
    """Too large for a finite float; never Python's own int digit limit, a bare ValueError."""
    with pytest.raises(json.JSONDecodeError):
        loads("9" * 5000)


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("18446744073709551615", 18446744073709551615),
        ("-9223372036854775808", -9223372036854775808),
        ("18446744073709551616", 1.8446744073709552e19),
        ("-9223372036854775809", -9.223372036854776e18),
        ("123456789012345678901234567890", 1.2345678901234568e29),
        ("-0", 0),
    ],
)
def test_reading_an_integer_outside_the_64_bit_range_gives_a_float(text: str, expected: float) -> None:
    value = loads(text)
    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    "text",
    [
        '"' + chr(92) + "ud800" + '"',
        '{"' + chr(92) + "udcff" + '": 1}',
        '"a' + _BAD + '"',
    ],
    ids=["escaped-high", "escaped-low-in-key", "raw-surrogate"],
)
def test_reading_refuses_a_lone_surrogate(text: str) -> None:
    """A ``--set`` or ``--body-json`` argument with an undecodable byte arrives as a raw surrogate."""
    with pytest.raises(json.JSONDecodeError):
        loads(text)


@pytest.mark.os_agnostic
def test_reading_keeps_a_surrogate_pair() -> None:
    text = '"' + chr(92) + "ud83d" + chr(92) + "ude00" + '"'
    assert loads(text) == chr(0x1F600)


@pytest.mark.os_agnostic
@pytest.mark.skipif(
    sys.version_info < (3, 12),
    reason="the stdlib scanner of Python 3.10/3.11 stops near 1000 levels (a documented difference)",
)
def test_reading_nests_to_1024_levels() -> None:
    assert loads("[" * 1024 + "]" * 1024) is not None


@pytest.mark.os_agnostic
def test_reading_refuses_nesting_past_1024_levels_as_json() -> None:
    """Refused as JSON, never a bare RecursionError, on every Python."""
    with pytest.raises(json.JSONDecodeError, match="depth limit exceeded"):
        loads("[" * 1025 + "]" * 1025)


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    "text", ["", " ", chr(0xFEFF) + "1", "[1,]", "01"], ids=["empty", "blank", "bom", "comma", "zero"]
)
def test_reading_refuses_what_orjson_refuses_as_syntax(text: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        loads(text)


@pytest.mark.os_agnostic
def test_a_refusal_to_read_is_a_value_error() -> None:
    """``--set`` falls back to the raw text on any ``ValueError``."""
    with pytest.raises(ValueError):
        loads("NaN")


# ---------------------------------------------------------------------------
# Byte input, as JsonBackend and import_json hand it over
# ---------------------------------------------------------------------------


@pytest.mark.os_agnostic
def test_reading_bytes_gives_what_reading_the_text_gives() -> None:
    text = '{"k": ["caf' + chr(0xE9) + '", 1, 18446744073709551616]}'
    assert loads(text.encode("utf-8")) == loads(text) == {"k": ["caf" + chr(0xE9), 1, 1.8446744073709552e19]}


@pytest.mark.os_agnostic
@pytest.mark.parametrize(
    "data",
    [
        bytes([0xEF, 0xBB, 0xBF]) + b"1",
        bytes([0xFF]),
        b'"' + bytes([0xFF]) + b'"',
        "1".encode("utf-16"),
        "1".encode("utf-32"),
        b'"' + bytes([0xED, 0xA0, 0x80]) + b'"',
        b"",
    ],
    ids=["utf8-bom", "invalid-utf8", "invalid-utf8-in-string", "utf16", "utf32", "encoded-surrogate", "empty"],
)
def test_reading_bytes_refuses_what_orjson_refuses(data: bytes) -> None:
    with pytest.raises(json.JSONDecodeError):
        loads(data)


@pytest.mark.os_agnostic
def test_reading_bytes_refuses_invalid_utf8_as_a_value_error() -> None:
    with pytest.raises(ValueError, match="not valid UTF-8"):
        loads(bytes([0xFF]))


@pytest.mark.os_agnostic
def test_reading_text_refuses_a_kept_byte_order_mark() -> None:
    with pytest.raises(json.JSONDecodeError):
        loads(chr(0xFEFF) + "1")
