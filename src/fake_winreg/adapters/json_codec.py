"""JSON over the standard library, writing and reading with orjson 3.13's answers.

Every JSON byte fake_winreg writes (``JsonBackend.save``, ``export_json``, the SQLite value
column) and every JSON text it reads (``JsonBackend`` and ``import_json`` files, the SQLite value
column, ``--set`` values) goes through here. The contract is orjson 3.13.0's output and refusals,
byte for byte and value for value: the format existing snapshot files and databases already hold.
Each rule below was measured against it. pwshpy carries the same module
(``pwshpy.adapters.native.json_codec``); a fix to one belongs in both.

Writing (:func:`dumps`), where stdlib ``json.dumps`` differs from orjson by default:

- Compact separators (``,`` and ``:``), UTF-8 output (never ``\\uXXXX`` for non-ASCII), and with
  ``indent`` two spaces with ``": "`` as orjson's ``OPT_INDENT_2`` writes.
- NaN and infinity become ``null``; stdlib would write the non-JSON tokens ``NaN`` / ``Infinity``.
- A float whose shortest form has a decimal exponent of -5 to -9 is spelled as orjson spells it:
  ``0.00001`` for ``1e-05`` and ``1e-7`` for ``1e-07``. Every other float is ``repr(float)``.
- An integer outside ``-2**63 .. 2**64-1``, a mapping key that is not exactly ``str``, text holding
  a lone surrogate, and nesting deeper than 254 lists, tuples, dicts or dataclasses are refused with
  orjson's message, as :class:`JsonEncodeError` (a ``TypeError``, as ``orjson.JSONEncodeError``).
- ``datetime`` / ``date`` / ``time`` (exact types) are written as orjson's RFC 3339 text, a UUID as
  its string, an ``Enum`` as its value, a dataclass as an object of its public attributes; a
  subclass of ``str``, ``int``, ``list`` or ``dict`` as its base type. Anything else goes to
  ``default`` (followed for up to 255 chained calls), or is refused.

Reading (:func:`loads`), where stdlib ``json.loads`` accepts what orjson refuses:

- ``NaN``, ``Infinity`` and ``-Infinity``, a number too large to be a finite float (``1e400``),
  text holding a lone surrogate (a ``\\ud800`` escape or an unpaired surrogate character) and
  nesting deeper than 1024 levels are refused, as :class:`json.JSONDecodeError` (orjson's
  ``JSONDecodeError`` subclasses it).
- An integer outside ``-2**63 .. 2**64-1`` is read as a float, as orjson does.
- Bytes must be UTF-8 without a byte order mark: invalid UTF-8 (UTF-16 included, which stdlib
  ``json.loads`` would detect and accept) and a BOM are refused, as orjson refuses them.

Differences that remain: a refusal's message and position can differ from orjson's; on Python
3.10 and 3.11 the stdlib parser gives up near Python's recursion limit (about 1000 levels), below
orjson's 1024, which only a document nested that deep can meet; and a tuple counts as a level
here, where orjson writes 255 nested tuples, or lists each wrapped in a tuple without any limit.
orjson's tuple path keeps no consistent count (a tuple holding a dataclass nested a few hundred
levels deep aborted the process with heap corruption when measured), so it is no reference.

Contents:
    * :class:`JsonEncodeError` - a value :func:`dumps` refuses to write.
    * :func:`dumps` - a value as JSON bytes.
    * :func:`loads` - the value a JSON text holds.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import json
import math
import re
import uuid
from collections.abc import Callable
from json.encoder import encode_basestring
from typing import TYPE_CHECKING, Final, cast

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

#: The lowest integer orjson writes or reads as an int.
_INT_MIN: Final[int] = -(2**63)

#: The highest integer orjson writes or reads as an int.
_INT_MAX: Final[int] = 2**64 - 1

#: Integer text longer than this is past the 64-bit range; kept away from ``int()``, whose
#: 4300-digit conversion limit would raise a different error.
_MAX_INT_TEXT: Final[int] = 20

#: The deepest nesting of lists, dicts and dataclasses orjson writes; level 255 is refused.
#: Tuples are counted too (see the module docstring).
_ENCODE_MAX_DEPTH: Final[int] = 254

#: The longest chain of ``default`` calls orjson follows for one value.
_DEFAULT_MAX_CALLS: Final[int] = 255

#: The deepest nesting orjson reads; level 1025 is refused.
_DECODE_MAX_DEPTH: Final[int] = 1024

#: Any UTF-16 surrogate code point; one alone in a ``str`` has no UTF-8 form.
_SURROGATE: Final[re.Pattern[str]] = re.compile(f"[{chr(0xD800)}-{chr(0xDFFF)}]")

#: Types orjson writes natively only as exactly that type, never a subclass.
_EXACT_NATIVE: Final[tuple[type, ...]] = (bool, float, tuple, dt.datetime, dt.date, dt.time, uuid.UUID)

#: Python's ``Py_TPFLAGS_HEAPTYPE``: a class defined in Python code, whose C ``tp_name`` (what
#: orjson's refusal names) is its bare name rather than ``module.name``.
_HEAP_TYPE_FLAG: Final[int] = 1 << 9

Default = Callable[[object], object]


class JsonEncodeError(TypeError):
    """A value :func:`dumps` refuses to write, with orjson's message.

    A ``TypeError``, as ``orjson.JSONEncodeError`` was, so a caller catching ``TypeError`` keeps
    working.

    Example:
        >>> issubclass(JsonEncodeError, TypeError)
        True
    """


def dumps(value: object, *, default: Default | None = None, indent: bool = False) -> bytes:
    """Return ``value`` as UTF-8 JSON bytes, exactly as ``orjson.dumps`` wrote it.

    Args:
        value: The value to write (see the module docstring for what is written natively).
        default: Called with a value that is not written natively; its result is written in the
            value's place. fake_winreg's own callers pass none; the hook keeps this module the
            same as pwshpy's.
        indent: Indent by two spaces (orjson's ``OPT_INDENT_2``); compact otherwise.

    Returns:
        The JSON text as UTF-8 bytes, without a trailing newline.

    Raises:
        JsonEncodeError: For an integer outside ``-2**63 .. 2**64-1``, a key that is not a ``str``,
            text with a lone surrogate, nesting past 254 levels, a ``time`` with a ``tzinfo``, or a
            value neither written natively nor by ``default``; a ``default`` that raises is the
            ``__cause__``.

    Examples:
        >>> dumps({"a": [1, 1.5e-05, float("nan"), "\\u00e4"]})
        b'{"a":[1,0.000015,null,"\\xc3\\xa4"]}'
        >>> dumps({"a": 1}, indent=True)
        b'{\\n  "a": 1\\n}'
    """
    chunks: list[str] = []
    _Encoder(default, indent=indent, chunks=chunks).write(value, 0)
    return "".join(chunks).encode("utf-8")


def loads(data: bytes | str) -> object:
    """Return the value JSON ``data`` holds, refusing what ``orjson.loads`` refuses.

    Args:
        data: The JSON document, as UTF-8 bytes or as text.

    Returns:
        The parsed value: dicts, lists, strings, ints, floats, booleans and None. An integer outside
        ``-2**63 .. 2**64-1`` comes back as a float.

    Raises:
        json.JSONDecodeError: The data is not UTF-8 JSON, or holds a byte order mark, ``NaN`` /
            ``Infinity``, a number too large for a finite float, a lone surrogate, or nesting deeper
            than 1024 levels.

    Examples:
        >>> loads('{"a": [1, 18446744073709551616]}')
        {'a': [1, 1.8446744073709552e+19]}
        >>> loads("NaN")
        Traceback (most recent call last):
        ...
        json.decoder.JSONDecodeError: NaN is not a JSON value: line 1 column 1 (char 0)
        >>> loads(b'"caf\\xc3\\xa9"')
        'caf\xe9'
    """
    text = _utf8_text(data)
    try:
        value: object = json.loads(text, parse_int=_read_int, parse_float=_read_float, parse_constant=_refuse_constant)
    except _RefusedNumberError as error:
        raise json.JSONDecodeError(str(error), text, 0) from None
    except RecursionError:
        raise json.JSONDecodeError("depth limit exceeded", text, 0) from None
    _refuse_what_orjson_refuses(text, value)
    return value


def _utf8_text(data: bytes | str) -> str:
    """``data`` as text; bytes that are not strict UTF-8 are refused as JSON, as orjson does.

    Decoding here, rather than handing bytes to ``json.loads``, keeps stdlib from detecting and
    accepting UTF-16/UTF-32 or stripping a BOM. A kept BOM is refused by the parser itself.
    """
    if isinstance(data, str):
        return data
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise json.JSONDecodeError("str is not valid UTF-8: surrogates not allowed", "", 0) from None


class _RefusedNumberError(ValueError):
    """A number or constant orjson refuses, raised from inside the stdlib parse hooks."""


def _read_int(text: str) -> int | float:
    """Read an integer literal as orjson does: an int inside the 64-bit range, else a float."""
    if len(text) > _MAX_INT_TEXT:
        return _read_float(text)
    number = int(text)
    return number if _INT_MIN <= number <= _INT_MAX else float(text)


def _read_float(text: str) -> float:
    """Read a number literal as a float, refusing one too large to be finite, as orjson does."""
    number = float(text)
    if not math.isfinite(number):
        raise _RefusedNumberError("number is infinity when parsed as double")
    return number


def _refuse_constant(name: str) -> object:
    """Refuse ``NaN``, ``Infinity`` and ``-Infinity``, which are not JSON and which orjson refuses."""
    raise _RefusedNumberError(f"{name} is not a JSON value")


def _refuse_what_orjson_refuses(text: str, value: object) -> None:
    """Refuse a parsed ``value`` that nests past 1024 levels or holds a lone surrogate.

    Walks only when the text could hold either: enough brackets to nest that deep, or a ``\\u``
    escape or non-ASCII text that could carry a surrogate. Iterative, because the document can be
    deeper than Python's recursion limit allows a recursive walk to go.
    """
    deep = text.count("[") + text.count("{") > _DECODE_MAX_DEPTH
    surrogate = not text.isascii() or "\\u" in text
    if not deep and not surrogate:
        return
    pending: list[tuple[object, int]] = [(value, 0)]
    while pending:
        node, depth = pending.pop()
        if isinstance(node, str):
            if surrogate and _SURROGATE.search(node) is not None:
                raise json.JSONDecodeError("str is not valid UTF-8: surrogates not allowed", text, 0)
        elif isinstance(node, dict):
            _refuse_deeper(depth, text)
            mapping = cast("dict[str, object]", node)
            pending.extend((key, depth + 1) for key in mapping)
            pending.extend((item, depth + 1) for item in mapping.values())
        elif isinstance(node, list):
            _refuse_deeper(depth, text)
            pending.extend((item, depth + 1) for item in cast("list[object]", node))


def _refuse_deeper(depth: int, text: str) -> None:
    if depth >= _DECODE_MAX_DEPTH:
        raise json.JSONDecodeError("depth limit exceeded", text, 0)


class _Encoder:
    """One :func:`dumps` call: the ``default`` hook, the layout, and the text written so far."""

    def __init__(self, default: Default | None, *, indent: bool, chunks: list[str]) -> None:
        self._default = default
        self._indent = indent
        self._out = chunks

    def write(self, value: object, depth: int) -> None:
        """Append ``value`` at nesting ``depth`` (the containers enclosing it)."""
        kind = type(value)
        if kind is str:
            self._out.append(_text(cast("str", value)))
        elif kind is dict:
            self._mapping(cast("dict[object, object]", value).items(), depth)
        elif kind is list or kind is tuple:
            self._sequence(cast("list[object]", value), depth)
        elif kind is int:
            self._out.append(_integer(cast("int", value)))
        elif kind is float:
            self._out.append(_float(cast("float", value)))
        elif value is None:
            self._out.append("null")
        elif kind is bool:
            self._out.append("true" if value else "false")
        else:
            self._unusual(value, depth)

    def _unusual(self, value: object, depth: int) -> None:
        """Write a value that is not one of the plain JSON types, in orjson's order of checks."""
        native = _native_text(value)
        if native is not None:
            self._out.append(native)
        elif isinstance(value, str):
            self._out.append(_text(value))
        elif isinstance(value, int):
            self._out.append(_integer(int(value)))
        elif isinstance(value, list):
            self._sequence(cast("list[object]", value), depth)
        elif isinstance(value, dict):
            self._mapping(cast("dict[object, object]", value).items(), depth)
        elif hasattr(type(value), "__dataclass_fields__"):
            self._mapping(_dataclass_items(value), depth)
        elif isinstance(value, enum.Enum):
            self.write(cast("object", value.value), depth)
        else:
            self.write(self._call_default(value), depth)

    def _call_default(self, value: object) -> object:
        """Follow ``default`` until it returns something written natively, as orjson does."""
        if self._default is None:
            raise JsonEncodeError(f"Type is not JSON serializable: {_type_name(value)}")
        current = value
        for _ in range(_DEFAULT_MAX_CALLS):
            try:
                current = self._default(current)
            except Exception as error:
                raise JsonEncodeError(f"Type is not JSON serializable: {_type_name(current)}") from error
            if _written_natively(current):
                return current
        raise JsonEncodeError("default serializer exceeds recursion limit")

    def _sequence(self, items: list[object] | tuple[object, ...], depth: int) -> None:
        inner = self._enter(depth)
        if not items:
            self._out.append("[]")
            return
        separator = self._open("[", inner)
        for index, item in enumerate(items):
            if index:
                self._out.append(separator)
            self.write(item, inner)
        self._close("]", inner)

    def _mapping(self, items: object, depth: int) -> None:
        inner = self._enter(depth)
        pairs = list(cast("list[tuple[object, object]]", items))
        if not pairs:
            self._out.append("{}")
            return
        separator = self._open("{", inner)
        colon = ": " if self._indent else ":"
        for index, (key, item) in enumerate(pairs):
            if type(key) is not str:
                raise JsonEncodeError("Dict key must be str")
            if index:
                self._out.append(separator)
            self._out.append(_text(key))
            self._out.append(colon)
            self.write(item, inner)
        self._close("}", inner)

    @staticmethod
    def _enter(depth: int) -> int:
        if depth >= _ENCODE_MAX_DEPTH:
            raise JsonEncodeError("Recursion limit reached")
        return depth + 1

    def _open(self, bracket: str, inner: int) -> str:
        """Append the opening ``bracket`` of a non-empty container; return the separator between items."""
        if not self._indent:
            self._out.append(bracket)
            return ","
        newline = "\n" + "  " * inner
        self._out.append(bracket + newline)
        return "," + newline

    def _close(self, bracket: str, inner: int) -> None:
        self._out.append(("\n" + "  " * (inner - 1) + bracket) if self._indent else bracket)


def _text(value: str) -> str:
    """``value`` as a JSON string literal; text with a lone surrogate is refused, as orjson does."""
    if not value.isascii() and _SURROGATE.search(value) is not None:
        raise JsonEncodeError("str is not valid UTF-8: surrogates not allowed")
    return encode_basestring(value)


def _integer(value: int) -> str:
    if not _INT_MIN <= value <= _INT_MAX:
        raise JsonEncodeError("Integer exceeds 64-bit range")
    return int.__repr__(value)


def _float(value: float) -> str:
    """``value`` as orjson writes it: ``null`` when not finite, else its shortest round-trip form.

    The digits are ``repr(float)``'s; only a decimal exponent of -5 to -9 is spelled differently:
    orjson writes ``0.00001`` and ``1e-7`` where ``repr`` writes ``1e-05`` and ``1e-07``.

    Examples:
        >>> [_float(v) for v in (1.5, 1e-05, -2.5e-05, 1e-07, 1e-10, 1e16, float("inf"))]
        ['1.5', '0.00001', '-0.000025', '1e-7', '1e-10', '1e+16', 'null']
    """
    if not math.isfinite(value):
        return "null"
    text = float.__repr__(value)
    mantissa, marker, exponent = text.partition("e-0")
    if not marker:
        return text
    if exponent != "5":
        return f"{mantissa}e-{exponent}"
    sign = "-" if mantissa.startswith("-") else ""
    return f"{sign}0.0000{mantissa.lstrip('-').replace('.', '')}"


def _native_text(value: object) -> str | None:
    """The JSON text orjson writes for a datetime, date, time or UUID (exact types), else None."""
    kind = type(value)
    if kind is dt.datetime:
        return f'"{_datetime(cast("dt.datetime", value))}"'
    if kind is dt.date:
        return f'"{cast("dt.date", value).isoformat()}"'
    if kind is dt.time:
        moment = cast("dt.time", value)
        if moment.tzinfo is not None:
            raise JsonEncodeError("datetime.time must not have tzinfo set")
        return f'"{moment.isoformat()}"'
    if kind is uuid.UUID:
        return f'"{value}"'
    return None


def _datetime(moment: dt.datetime) -> str:
    """``moment`` as orjson writes it: ISO 8601, an aware one with a ``+HH:MM`` offset.

    orjson writes a tz-aware value whose ``utcoffset()`` is None as ``+00:00``, and rounds an offset
    that is not a whole minute to the nearest minute, half up, within its hour (historic local mean
    times carry seconds).

    Examples:
        >>> _datetime(dt.datetime(2024, 1, 2, 3, 4, 5, 6))
        '2024-01-02T03:04:05.000006'
        >>> _datetime(dt.datetime(2024, 1, 2, tzinfo=dt.timezone(dt.timedelta(seconds=-3630))))
        '2024-01-02T00:00:00-01:01'
    """
    naive = moment.replace(tzinfo=None).isoformat()
    if moment.tzinfo is None:
        return naive
    offset = moment.utcoffset() or dt.timedelta(0)
    seconds = offset.days * 86400 + offset.seconds
    sign = "-" if seconds < 0 else "+"
    hours, rest = divmod(abs(seconds), 3600)
    return f"{naive}{sign}{hours:02d}:{(rest + 30) // 60:02d}"


def _dataclass_items(value: object) -> list[tuple[object, object]]:
    """A dataclass instance's pairs as orjson writes them: public attributes, in definition order.

    Without ``__slots__`` orjson writes the instance ``__dict__`` (an attribute set in
    ``__post_init__`` included); with slots, the fields. Names starting with ``_`` are skipped.
    """
    attributes = getattr(value, "__dict__", None)
    if isinstance(attributes, dict):
        pairs = cast("dict[str, object]", attributes).items()
        return [(name, item) for name, item in pairs if not name.startswith("_")]
    fields = dataclasses.fields(cast("DataclassInstance", value))
    return [(field.name, getattr(value, field.name)) for field in fields if not field.name.startswith("_")]


def _written_natively(value: object) -> bool:
    """Whether :class:`_Encoder` writes ``value`` without calling ``default``."""
    # A float subclass is not among them: orjson hands it to ``default`` like any unknown type.
    return (
        value is None
        or type(value) in _EXACT_NATIVE
        or isinstance(value, (str, int, list, dict, enum.Enum))
        or hasattr(type(value), "__dataclass_fields__")
    )


def _type_name(value: object) -> str:
    """The type name orjson's refusal names: C ``tp_name``, i.e. ``module.name`` for a C type.

    Examples:
        >>> _type_name(1j), _type_name(dt.timedelta(1))
        ('complex', 'datetime.timedelta')
    """
    kind = type(value)
    if kind.__flags__ & _HEAP_TYPE_FLAG or kind.__module__ == "builtins":
        return kind.__name__
    return f"{kind.__module__}.{kind.__name__}"


__all__ = ["JsonEncodeError", "dumps", "loads"]
