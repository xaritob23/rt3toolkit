"""Синтетические сохранения RT3 для тестов (денег и настоящих файлов нет)."""

from __future__ import annotations

import random
import struct
from typing import Iterable, Optional, Tuple

from rt3kit import savefmt

COLLECTION_OFFSET = 0x8000


def build_save(
    companies: Iterable[Tuple[str, float]],
    capacity: int = 5,
    version: int = 9701,
    source_map: str = "British Isles.gmp",
    with_payload: bool = False,
) -> bytes:
    """Собрать файл, повторяющий описанную структуру контейнера 9701."""
    companies = list(companies)
    count = len(companies)
    capacity = max(capacity, count)
    payload_len = ((capacity + 8) >> 3) if with_payload else 0
    data = bytearray(0)
    header_len = COLLECTION_OFFSET
    data += bytearray(header_len)
    struct.pack_into("<I", data, 0, version)
    if source_map:
        raw = source_map.encode("ascii")
        data[savefmt.SOURCE_MAP_OFFSET : savefmt.SOURCE_MAP_OFFSET + len(raw)] = raw

    collection = bytearray()
    collection += struct.pack("<IIIII", savefmt.COMPANY_OUTER_TAG, savefmt.COMPANY_INNER_TAG, 1,
                              savefmt.COMPANY_RECORD_BYTES, 5)
    collection += struct.pack("<II", 0, capacity)  # open, capacity
    collection += struct.pack("<II", count, count)  # active, active again
    collection += struct.pack("<III", 1, 0, 0)  # level 0
    collection += struct.pack("<III", 1 if payload_len else 0, 0, 0)  # level 1
    collection += struct.pack("<III", 0, 0, 0)
    collection += struct.pack("<III", 0, 0, 0)
    if payload_len:
        collection += bytes([0xAA]) * payload_len

    for slot, (name, cash) in enumerate(companies):
        record = bytearray(savefmt.COMPANY_RECORD_BYTES)
        struct.pack_into("<i", record, 0, slot)
        raw_name = name.encode("ascii")[: savefmt.COMPANY_NAME_LEN - 1]
        record[4 : 4 + len(raw_name)] = raw_name
        struct.pack_into("<i", record, savefmt.COMPANY_ACTIVE_OFFSET, 1)
        struct.pack_into("<i", record, savefmt.COMPANY_SHARES_OFFSET, 400_000)
        struct.pack_into("<d", record, savefmt.CASH_FIELD_OFFSET, float(cash))
        collection += record

    collection += struct.pack("<II", savefmt.COMPANY_END_TAG_A, savefmt.COMPANY_END_TAG_B)
    data += collection
    data += bytes(64)
    return bytes(data)


def build_map(version: int = 9701, seed: int = 1) -> bytes:
    """Карта без компаний: только версия и имя карты."""
    rng = random.Random(seed)
    data = bytearray(0x8000)
    struct.pack_into("<I", data, 0, version)
    raw = b"Go West!.gmp"
    data[savefmt.SOURCE_MAP_OFFSET : savefmt.SOURCE_MAP_OFFSET + len(raw)] = raw
    return bytes(data)
