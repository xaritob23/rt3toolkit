import struct

import pytest

from rt3kit import vtypes
from rt3kit.memory import BufferBackend
from rt3kit.scanner import ScanError, Scanner


@pytest.fixture()
def backend():
    backend = BufferBackend(pid=1)
    heap = backend.add_block(0x10000000, 0x10000)
    backend.add_block(0x20000000, 0x1000)
    struct.pack_into("<i", heap, 0x100, 1_500_000)
    struct.pack_into("<i", heap, 0x400, 1_500_000)
    struct.pack_into("<d", heap, 0x800, 1_500_000.0)
    return backend


def test_exact_scan_finds_both_int32(backend):
    scanner = Scanner(backend)
    stats = scanner.first_scan("int32", 1_500_000)
    assert stats.candidates == 2
    assert stats.scanned_bytes >= 0x11000
    addrs = {candidate.address for candidate in scanner.candidates(0, 10)}
    assert addrs == {0x10000100, 0x10000400}


def test_next_scan_exact_narrows_to_changed_address(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    backend.write(0x10000100, struct.pack("<i", 900_000))
    stats = scanner.next_scan("exact", 900_000)
    assert stats.candidates == 1
    assert scanner.addrs == [0x10000100]
    assert scanner.peek(0x10000100) == 900_000


def test_changed_filter(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    backend.write(0x10000400, struct.pack("<i", 1_500_001))
    stats = scanner.next_scan("changed")
    assert stats.candidates == 1
    assert scanner.addrs == [0x10000400]


def test_unchanged_and_increased(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    backend.write(0x10000400, struct.pack("<i", 2_000_000))
    assert scanner.next_scan("unchanged").candidates == 1
    assert scanner.addrs == [0x10000100]

    backend.write(0x10000400, struct.pack("<i", 1_500_000))
    scanner.first_scan("int32", 1_500_000)
    backend.write(0x10000400, struct.pack("<i", 2_000_000))
    assert scanner.next_scan("increased").candidates == 1
    assert scanner.addrs == [0x10000400]


def test_unknown_initial_then_increased(backend):
    scanner = Scanner(backend)
    stats = scanner.first_scan("double", None)
    assert stats.candidates == -1
    assert scanner.count is None
    backend.write(0x10000800, struct.pack("<d", 1_600_000.0))
    stats = scanner.next_scan("increased")
    assert stats.candidates == 1
    assert scanner.addrs == [0x10000800]


def test_range_filter(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    stats = scanner.next_scan("range", low=1_400_000, high=1_600_000)
    assert stats.candidates == 2


def test_write_and_peek(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    scanner.write(0x10000100, 42)
    assert scanner.peek(0x10000100) == 42


def test_requires_first_scan(backend):
    scanner = Scanner(backend)
    with pytest.raises(ScanError):
        scanner.next_scan("changed")


def test_truncation(backend):
    scanner = Scanner(backend, max_results=1)
    stats = scanner.first_scan("int32", 1_500_000)
    assert stats.truncated is True
    assert stats.candidates == 1


def test_float_scan(backend):
    scanner = Scanner(backend)
    backend.write(0x10000900, struct.pack("<f", 96.0))
    stats = scanner.first_scan("float", 96)
    assert 0x10000900 in scanner.addrs


def test_reset(backend):
    scanner = Scanner(backend)
    scanner.first_scan("int32", 1_500_000)
    scanner.reset()
    assert scanner.state()["active"] is False
    assert scanner.count == 0
