"""Разбор контейнера сохранений/карт RT3 (.gms, .gmc, .gmp) и правка денег компании.

Формат восстановлен сообществом (проект rt3engine, MIT):
docs/evidence/gmc-save-v1.md, gmp-actors-v1.md, company-finance-v1.md.

Что известно точно и используется здесь:

* слово версии — первые 4 байта little-endian (наблюдались 9701, 9801, 9901);
* имя исходной карты — NUL-строка фиксированной длины в смещении 0x73D0;
* коллекция компаний — блок с тегами 0x32CE / 0x61A9, записи по 30 340 байт;
* в записи компании: id (+0x00, i32), имя (+0x04, 64 байта ASCII),
  бухгалтерская книга (+0xD7F, 43 строки × 11 значений f64, столбец 0 —
  текущий год), строка 13 — «Cash».

Правка денег — экспериментальная: файл сначала копируется в резервную копию,
после записи структура перечитывается и проверяется.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

VERSION_OFFSET = 0
SOURCE_MAP_OFFSET = 0x73D0
SOURCE_MAP_LEN = 51

COMPANY_OUTER_TAG = 0x32CE
COMPANY_INNER_TAG = 0x61A9
COMPANY_END_TAG_A = 0x61AA
COMPANY_END_TAG_B = 0x61AB
COMPANY_RECORD_BYTES = 30340
COMPANY_NAME_OFFSET = 0x04
COMPANY_NAME_LEN = 64
COMPANY_ACTIVE_OFFSET = 0x3F
COMPANY_SHARES_OFFSET = 0x47
COMPANY_LEDGER_OFFSET = 0xD7F
LEDGER_LINES = 43
LEDGER_COLUMNS = 11
CASH_LINE = 13
CASH_FIELD_OFFSET = COMPANY_LEDGER_OFFSET + (CASH_LINE - 1) * LEDGER_COLUMNS * 8  # 0x119F

_COLLECTION_HEADER_BYTES = 0x24
_LEVEL_TABLE_BYTES = 4 * 12

VERSION_LABELS = {
    9701: "формат 9701 (vanilla 1.05, самый распространённый)",
    9801: "формат 9801 (встречается в отдельных сценариях 1.05)",
    9901: "формат 9901 (community patch 1.06-full)",
    9609: "формат 9609 (legacy-карты)",
    9610: "формат 9610 (legacy-карты)",
}

#: расширения файлов, которые умеет читать тулкит
SAVE_SUFFIXES = (".gms", ".gmc", ".gmp")


class SaveFormatError(RuntimeError):
    """Файл не похож на сохранение/карту RT3."""


@dataclass
class CompanyRecord:
    offset: int
    slot: int
    name: str
    active: bool
    shares: int
    cash: float

    def as_dict(self) -> dict:
        return {
            "slot": self.slot,
            "name": self.name,
            "active": self.active,
            "shares": self.shares,
            "cash": round(self.cash, 2),
            "cash_offset": CASH_FIELD_OFFSET,
            "record_offset": self.offset,
        }


@dataclass
class CompanyCollection:
    tag_offset: int
    records_start: int
    record_bytes: int
    capacity: int
    active: int
    record_count: int
    used_level_payload: bool
    companies: List[CompanyRecord] = field(default_factory=list)

    @property
    def end_offset(self) -> int:
        return self.records_start + self.record_count * self.record_bytes

    def as_dict(self) -> dict:
        return {
            "tag_offset": self.tag_offset,
            "records_start": self.records_start,
            "record_bytes": self.record_bytes,
            "capacity": self.capacity,
            "active": self.active,
            "record_count": self.record_count,
            "level_payload": self.used_level_payload,
            "companies": [c.as_dict() for c in self.companies],
        }


# ---------------------------------------------------------------------------
# общие поля контейнера
# ---------------------------------------------------------------------------


def version_word(data: bytes) -> int:
    if len(data) < 4:
        raise SaveFormatError("файл слишком короткий — это не сохранение RT3")
    return struct.unpack_from("<I", data, VERSION_OFFSET)[0]


def version_label(version: int) -> str:
    return VERSION_LABELS.get(version, "неизвестный формат %d" % version)


def source_map(data: bytes) -> Optional[str]:
    """Имя карты, из которой сделано сохранение (может отсутствовать)."""
    if len(data) < SOURCE_MAP_OFFSET + SOURCE_MAP_LEN:
        return None
    raw = data[SOURCE_MAP_OFFSET : SOURCE_MAP_OFFSET + SOURCE_MAP_LEN]
    raw = raw.split(b"\0", 1)[0]
    if not raw:
        return None
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in text):
        return None
    if not text.lower().endswith((".gmp", ".gms", ".gmc")):
        return None
    return text


# ---------------------------------------------------------------------------
# коллекция компаний
# ---------------------------------------------------------------------------


def _u32(data: bytes, offset: int) -> Optional[int]:
    if offset + 4 > len(data):
        return None
    return struct.unpack_from("<I", data, offset)[0]


def _i32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<i", data, offset)[0]


def _f64(data: bytes, offset: int) -> float:
    return struct.unpack_from("<d", data, offset)[0]


def _read_name(data: bytes, offset: int, length: int) -> str:
    raw = data[offset : offset + length].split(b"\0", 1)[0]
    return raw.decode("ascii", errors="replace").strip()


def _looks_like_name(text: str) -> bool:
    return bool(text) and all(0x20 <= ord(ch) <= 0x7E for ch in text)


def _read_company(data: bytes, offset: int, slot: int) -> CompanyRecord:
    return CompanyRecord(
        offset=offset,
        slot=slot,
        name=_read_name(data, offset + COMPANY_NAME_OFFSET, COMPANY_NAME_LEN),
        active=bool(_i32(data, offset + COMPANY_ACTIVE_OFFSET)),
        shares=_i32(data, offset + COMPANY_SHARES_OFFSET),
        cash=_f64(data, offset + CASH_FIELD_OFFSET),
    )


def _candidate_starts(data: bytes, tag_offset: int, capacity: int) -> List[Tuple[int, bool]]:
    base = tag_offset + _COLLECTION_HEADER_BYTES + _LEVEL_TABLE_BYTES
    candidates = [(base, False)]
    payload = (capacity + 8) >> 3
    if payload:
        candidates.append((base + payload, True))
    return candidates


def _count_candidates(capacity: int, active: int) -> List[int]:
    values = []
    for value in (active, capacity):
        if 0 < value <= 4096 and value not in values:
            values.append(value)
    return values


def _validate_records(
    data: bytes, records_start: int, record_bytes: int, count: int
) -> Optional[List[CompanyRecord]]:
    end = records_start + count * record_bytes
    if end + 8 > len(data):
        return None
    if _u32(data, end) != COMPANY_END_TAG_A or _u32(data, end + 4) != COMPANY_END_TAG_B:
        return None
    companies: List[CompanyRecord] = []
    for slot in range(count):
        offset = records_start + slot * record_bytes
        if _i32(data, offset) != slot:
            return None
        company = _read_company(data, offset, slot)
        if company.name and not _looks_like_name(company.name):
            return None
        if not (-1e12 < company.cash < 1e12):
            return None
        companies.append(company)
    return companies


def parse_collection(data: bytes, tag_offset: int) -> Optional[CompanyCollection]:
    """Разобрать коллекцию компаний по смещению внешнего тега."""
    outer = _u32(data, tag_offset)
    inner = _u32(data, tag_offset + 4)
    one = _u32(data, tag_offset + 8)
    record_bytes = _u32(data, tag_offset + 0xC)
    if (outer, inner, one, record_bytes) != (
        COMPANY_OUTER_TAG,
        COMPANY_INNER_TAG,
        1,
        COMPANY_RECORD_BYTES,
    ):
        return None
    capacity = _u32(data, tag_offset + 0x18) or 0
    active = _u32(data, tag_offset + 0x1C) or 0
    for start, payload_used in _candidate_starts(data, tag_offset, capacity):
        for count in _count_candidates(capacity, active):
            companies = _validate_records(data, start, COMPANY_RECORD_BYTES, count)
            if companies is not None:
                return CompanyCollection(
                    tag_offset=tag_offset,
                    records_start=start,
                    record_bytes=COMPANY_RECORD_BYTES,
                    capacity=capacity,
                    active=active,
                    record_count=count,
                    used_level_payload=payload_used,
                    companies=companies,
                )
    return None


def find_company_collections(data: bytes) -> List[CompanyCollection]:
    """Найти все коллекции компаний в файле."""
    needle = struct.pack("<II", COMPANY_OUTER_TAG, COMPANY_INNER_TAG)
    found: List[CompanyCollection] = []
    pos = data.find(needle)
    while pos != -1:
        collection = parse_collection(data, pos)
        if collection is not None:
            found.append(collection)
        pos = data.find(needle, pos + 4)
    return found


# ---------------------------------------------------------------------------
# деньги компании
# ---------------------------------------------------------------------------


def cash_offset(record_offset: int) -> int:
    return record_offset + CASH_FIELD_OFFSET


def collect_cash_block(record_offset: int, all_columns: bool = False) -> List[Tuple[int, bytes]]:
    """Байты для записи денег: текущий столбец (или все 11 столбцов строки 13)."""
    if not all_columns:
        return [(cash_offset(record_offset), b"\0" * 8)]
    line_start = record_offset + COMPANY_LEDGER_OFFSET + (CASH_LINE - 1) * LEDGER_COLUMNS * 8
    return [
        (line_start + column * 8, b"\0" * 8) for column in range(LEDGER_COLUMNS)
    ]


def patch_company_cash(
    data: bytearray,
    company: CompanyRecord,
    amount: float,
    all_columns: bool = False,
) -> int:
    """Записать деньги компании. Возвращает число изменённых полей."""
    raw = struct.pack("<d", float(amount))
    positions = collect_cash_block(company.offset, all_columns=all_columns)
    for offset, _old in positions:
        data[offset : offset + 8] = raw
    company.cash = float(amount)
    return len(positions)
