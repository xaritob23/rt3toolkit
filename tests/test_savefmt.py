import struct

import pytest

from rt3kit import savefmt

from .synth import build_map, build_save

COMPANIES = [("Great Republic", 1_100_000.0), ("Edinburgh Express", 42_000.5)]


@pytest.mark.parametrize("with_payload", [False, True])
def test_finds_company_collection(with_payload):
    data = build_save(COMPANIES, with_payload=with_payload)
    collections = savefmt.find_company_collections(data)
    assert len(collections) == 1
    collection = collections[0]
    assert collection.used_level_payload is with_payload
    assert [c.name for c in collection.companies] == [c[0] for c in COMPANIES]
    assert [c.cash for c in collection.companies] == [c[1] for c in COMPANIES]
    end = collection.end_offset
    assert struct.unpack_from("<I", data, end)[0] == savefmt.COMPANY_END_TAG_A
    assert struct.unpack_from("<I", data, end + 4)[0] == savefmt.COMPANY_END_TAG_B


def test_cash_field_offset_matches_documented_ledger():
    # 0xD7F + (13 - 1) * 11 * 8 == 0x119F
    assert savefmt.CASH_FIELD_OFFSET == 0x119F
    assert savefmt.COMPANY_LEDGER_OFFSET + 43 * 11 * 8 == 0x1C47


def test_patch_company_cash_changes_only_cash_field():
    data = bytearray(build_save(COMPANIES))
    collection = savefmt.find_company_collections(bytes(data))[0]
    target = collection.companies[0]
    offset = savefmt.cash_offset(target.offset)
    before = bytes(data)
    savefmt.patch_company_cash(data, target, 999_000_000.0)
    after = bytes(data)
    assert after[:offset] == before[:offset]
    assert after[offset + 8 :] == before[offset + 8 :]
    assert struct.unpack_from("<d", after, offset)[0] == 999_000_000.0


def test_patch_all_columns():
    data = bytearray(build_save(COMPANIES))
    collection = savefmt.find_company_collections(bytes(data))[0]
    company = collection.companies[1]
    assert savefmt.patch_company_cash(data, company, 7.0, all_columns=True) == 11
    line_start = company.offset + savefmt.COMPANY_LEDGER_OFFSET + (savefmt.CASH_LINE - 1) * 88
    for column in range(11):
        assert struct.unpack_from("<d", data, line_start + column * 8)[0] == 7.0


def test_version_and_source_map():
    data = build_map()
    assert savefmt.version_word(data) == 9701
    assert savefmt.source_map(data) == "Go West!.gmp"
    assert "9701" in savefmt.version_label(9701)


def test_garbage_is_not_a_save():
    data = b"not a save at all" + bytes(64)
    with pytest.raises(savefmt.SaveFormatError):
        savefmt.version_word(b"ab")


def test_no_collections_in_map():
    assert savefmt.find_company_collections(build_map()) == []


def test_corrupted_end_tags_are_rejected():
    data = bytearray(build_save(COMPANIES))
    collection = savefmt.find_company_collections(bytes(data))[0]
    struct.pack_into("<I", data, collection.end_offset, 0xDEADBEEF)
    assert savefmt.find_company_collections(bytes(data)) == []
