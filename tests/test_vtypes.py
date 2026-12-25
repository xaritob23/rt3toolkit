from rt3kit import vtypes


def test_size_and_pack_roundtrip():
    assert vtypes.size("int32") == 4
    assert vtypes.size("double") == 8
    for name, value in (("int32", -12345), ("uint32", 4_000_000_000), ("int64", 2**40),
                        ("float", 1.5), ("double", 4_500_000.25)):
        raw = vtypes.pack(name, value)
        assert len(raw) == vtypes.size(name)
        assert vtypes.unpack(name, raw) == value


def test_int_range_is_enforced():
    try:
        vtypes.pack("int32", 2**40)
    except ValueError as exc:
        assert "не помещается" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("ожидалась ошибка диапазона")


def test_parse_user_number():
    assert vtypes.parse_user_number("int32", "1 500 000") == 1_500_000
    assert vtypes.parse_user_number("int32", "$120000") == 120_000
    assert vtypes.parse_user_number("int32", "10m") == 10_000_000
    assert vtypes.parse_user_number("double", "2,5") == 2.5
    assert vtypes.parse_user_number("int32", "1,500,000") == 1_500_000
    assert vtypes.parse_user_number("int32", "-42") == -42


def test_format_value():
    assert vtypes.format_value("int32", 4500000) == "4500000"
    assert vtypes.format_value("float", 96.0) == "96"


def test_describe_lists_all_types():
    names = {item["name"] for item in vtypes.describe()}
    assert names == {"int32", "uint32", "int64", "float", "double"}
