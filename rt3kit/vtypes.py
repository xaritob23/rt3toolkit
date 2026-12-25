"""Типы значений, которые понимает сканер памяти RT3.

Все числа в процессе игры (и в сохранениях) хранятся little-endian,
поэтому здесь только "<" форматы.
"""

from __future__ import annotations

import struct
from enum import Enum
from typing import Union

Number = Union[int, float]


class ValueType(str, Enum):
    INT32 = "int32"
    UINT32 = "uint32"
    INT64 = "int64"
    FLOAT = "float"
    DOUBLE = "double"


#: формат struct -> размер в байтах
_SPECS = {
    ValueType.INT32: ("i", 4, -(2**31), 2**31 - 1),
    ValueType.UINT32: ("I", 4, 0, 2**32 - 1),
    ValueType.INT64: ("q", 8, -(2**63), 2**63 - 1),
    ValueType.FLOAT: ("f", 4, None, None),
    ValueType.DOUBLE: ("d", 8, None, None),
}

#: человекочитаемые подписи для интерфейса
LABELS = {
    ValueType.INT32: "int32 (целое, 4 байта)",
    ValueType.UINT32: "uint32 (беззнаковое, 4 байта)",
    ValueType.INT64: "int64 (целое, 8 байт)",
    ValueType.FLOAT: "float (дробное, 4 байта)",
    ValueType.DOUBLE: "double (дробное, 8 байт)",
}


def as_type(value: Union[str, ValueType]) -> ValueType:
    if isinstance(value, ValueType):
        return value
    try:
        return ValueType(str(value).strip().lower())
    except ValueError as exc:  # pragma: no cover - защита от опечаток
        raise ValueError(
            "неизвестный тип значения %r, доступны: %s"
            % (value, ", ".join(t.value for t in ValueType))
        ) from exc


def size(value_type: Union[str, ValueType]) -> int:
    return _SPECS[as_type(value_type)][1]


def is_float(value_type: Union[str, ValueType]) -> bool:
    return as_type(value_type) in (ValueType.FLOAT, ValueType.DOUBLE)


def pack(value_type: Union[str, ValueType], value: Number) -> bytes:
    vt = as_type(value_type)
    fmt, _size, lo, hi = _SPECS[vt]
    if vt in (ValueType.FLOAT, ValueType.DOUBLE):
        return struct.pack("<" + fmt, float(value))
    ivalue = int(value)
    if lo is not None and not (lo <= ivalue <= hi):
        raise ValueError("значение %d не помещается в %s" % (ivalue, vt.value))
    return struct.pack("<" + fmt, ivalue)


def unpack(value_type: Union[str, ValueType], data: bytes, offset: int = 0) -> Number:
    vt = as_type(value_type)
    fmt = _SPECS[vt][0]
    if offset + size(vt) > len(data):
        raise ValueError("недостаточно данных для чтения %s" % vt.value)
    return struct.unpack_from("<" + fmt, data, offset)[0]


def clamp(value_type: Union[str, ValueType], value: Number) -> Number:
    """Привести значение к допустимому диапазону типа."""
    vt = as_type(value_type)
    _fmt, _size, lo, hi = _SPECS[vt]
    if vt in (ValueType.FLOAT, ValueType.DOUBLE):
        return float(value)
    ivalue = int(value)
    if lo is not None:
        ivalue = max(lo, min(hi, ivalue))
    return ivalue


def parse_user_number(value_type: Union[str, ValueType], text: object) -> Number:
    """Разобрать число, введённое человеком: "1 500 000", "2,5e6", "$120000"."""
    if isinstance(text, (int, float)):
        return clamp(value_type, text)
    raw = str(text).strip()
    if not raw:
        raise ValueError("пустое значение")
    cleaned = (
        raw.replace("$", "")
        .replace("\u00a0", "")
        .replace(" ", "")
        .replace("_", "")
    )
    negative = cleaned.startswith("-")
    cleaned = cleaned.lstrip("+-")
    # "1,500,000" -> 1500000, "2,5" -> 2.5 (только для дробных типов)
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        if is_float(value_type):
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    for suffix, mult in (("k", 1_000), ("m", 1_000_000), ("b", 1_000_000_000)):
        low = cleaned.lower()
        if low.endswith(suffix) and len(low) > 1:
            cleaned = low[: -len(suffix)]
            value = float(cleaned) * mult
            return clamp(value_type, -value if negative else value)
    try:
        value = float(cleaned) if is_float(value_type) else int(cleaned, 10)
    except ValueError as exc:
        raise ValueError("не удалось разобрать число %r" % raw) from exc
    return clamp(value_type, -value if negative else value)


def format_value(value_type: Union[str, ValueType], value: Number) -> str:
    vt = as_type(value_type)
    if vt in (ValueType.FLOAT, ValueType.DOUBLE):
        return ("%.4f" % float(value)).rstrip("0").rstrip(".") or "0"
    return str(int(value))


def describe() -> list:
    """Список типов для API/UI."""
    return [
        {"name": t.value, "label": LABELS[t], "size": _SPECS[t][1]}
        for t in ValueType
    ]
