"""Доступ к памяти процесса: Win32-бэкенд и общий интерфейс.

Модуль импортируется на любой ОС: Win32-часть создаёт ctypes-биндинги
только при первом обращении, поэтому демо-режим и тесты работают и на Linux.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol, Tuple


class MemoryBackendError(RuntimeError):
    """Ошибка чтения/записи памяти."""


@dataclass(frozen=True)
class Region:
    """Один регион виртуальной памяти процесса."""

    base: int
    size: int
    protect: int = 0x04
    path: Optional[str] = None


#: защиты страниц, которые имеет смысл сканировать
PAGE_READWRITE = 0x04
PAGE_WRITECOPY = 0x08
PAGE_EXECUTE_READWRITE = 0x40
PAGE_EXECUTE_WRITECOPY = 0x80
SCANNABLE_PROTECTIONS = (
    PAGE_READWRITE,
    PAGE_WRITECOPY,
    PAGE_EXECUTE_READWRITE,
    PAGE_EXECUTE_WRITECOPY,
)
PAGE_GUARD = 0x100
MEM_COMMIT = 0x1000


class Backend(Protocol):
    """Интерфейс, который нужен сканеру и тренеру."""

    name: str
    pid: int
    is_32bit: bool

    def regions(self) -> List[Region]:
        ...

    def read(self, address: int, size: int) -> bytes:
        ...

    def write(self, address: int, data: bytes) -> None:
        ...


# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_ALL_ACCESS = 0x1F0FFF

_MAX_USER_ADDRESS_32 = 0x7FFFFFFF
_MAX_USER_ADDRESS_64 = 0x7FFFFFFEFFFF

_kernel32 = None


class _MemoryBasicInformation(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("__alignment1", wt.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
        ("__alignment2", wt.DWORD),
    ]


class _MemoryBasicInformation32(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
    ]


def _k32():
    global _kernel32
    if _kernel32 is None:
        if not sys.platform.startswith("win"):
            raise MemoryBackendError(
                "работа с памятью процесса доступна только в Windows"
            )
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        dll.OpenProcess.restype = wt.HANDLE
        dll.CloseHandle.argtypes = [wt.HANDLE]
        dll.CloseHandle.restype = wt.BOOL
        dll.ReadProcessMemory.argtypes = [
            wt.HANDLE,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        dll.ReadProcessMemory.restype = wt.BOOL
        dll.WriteProcessMemory.argtypes = [
            wt.HANDLE,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        dll.WriteProcessMemory.restype = wt.BOOL
        dll.VirtualQueryEx.argtypes = [
            wt.HANDLE,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        dll.VirtualQueryEx.restype = ctypes.c_size_t
        dll.VirtualProtectEx.argtypes = [
            wt.HANDLE,
            ctypes.c_void_p,
            ctypes.c_size_t,
            wt.DWORD,
            ctypes.POINTER(wt.DWORD),
        ]
        dll.VirtualProtectEx.restype = wt.BOOL
        dll.IsWow64Process.argtypes = [wt.HANDLE, ctypes.POINTER(wt.BOOL)]
        dll.IsWow64Process.restype = wt.BOOL
        _kernel32 = dll
    return _kernel32


def _raise_win_error(action: str) -> None:
    err = ctypes.get_last_error()
    raise MemoryBackendError(
        "%s не удалось (код Windows %d). "
        "Чаще всего помогает запуск RT3 Toolkit от имени администратора."
        % (action, err)
    )


class Win32Backend:
    """Чтение/запись памяти живого процесса RT3.exe (Windows, 32-битный процесс)."""

    is_win = True

    def __init__(self, pid: int, name: str = "rt3.exe"):
        self.pid = int(pid)
        self.name = name
        self._handle = None
        self.is_32bit = True
        self._open()

    # -- служебное ---------------------------------------------------------
    def _open(self) -> None:
        k32 = _k32()
        handle = k32.OpenProcess(PROCESS_ALL_ACCESS, False, self.pid)
        if not handle:
            handle = k32.OpenProcess(
                PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE,
                False,
                self.pid,
            )
        if not handle:
            _raise_win_error("открыть процесс %d" % self.pid)
        self._handle = handle
        # 32-битный Python => и целевой процесс точно 32-битный.
        self.is_32bit = ctypes.sizeof(ctypes.c_void_p) == 4
        try:
            wow64 = wt.BOOL(0)
            if k32.IsWow64Process(handle, ctypes.byref(wow64)):
                # WOW64 == True: 32-битный процесс на 64-битной системе.
                if wow64.value:
                    self.is_32bit = True
        except Exception:  # pragma: no cover - очень старые системы
            pass

    def close(self) -> None:
        if self._handle:
            try:
                _k32().CloseHandle(self._handle)
            finally:
                self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def alive(self) -> bool:
        return self._handle is not None

    @property
    def max_address(self) -> int:
        return _MAX_USER_ADDRESS_32 if self.is_32bit else _MAX_USER_ADDRESS_64

    # -- регионы -----------------------------------------------------------
    def regions(self) -> List[Region]:
        if not self._handle:
            raise MemoryBackendError("процесс не открыт")
        k32 = _k32()
        struct_cls = _MemoryBasicInformation32 if ctypes.sizeof(ctypes.c_void_p) == 4 else _MemoryBasicInformation
        mbi = struct_cls()
        result: List[Region] = []
        address = 0
        max_address = self.max_address
        while address < max_address:
            written = k32.VirtualQueryEx(
                self._handle, ctypes.c_void_p(address), ctypes.byref(mbi), ctypes.sizeof(mbi)
            )
            if not written:
                break
            base = int(mbi.BaseAddress or 0)
            size = int(mbi.RegionSize or 0)
            state = int(mbi.State or 0)
            protect = int(mbi.Protect or 0)
            if size <= 0:
                break
            if state == MEM_COMMIT and (protect & 0xFF) in SCANNABLE_PROTECTIONS and not (protect & PAGE_GUARD):
                result.append(Region(base=base, size=size, protect=protect))
            address = base + size
        return result

    # -- чтение/запись -----------------------------------------------------
    def read(self, address: int, size: int) -> bytes:
        if not self._handle or size <= 0:
            return b""
        k32 = _k32()
        buffer = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(
            self._handle, ctypes.c_void_p(address), ctypes.byref(buffer), size, ctypes.byref(got)
        )
        if not ok:
            return b""
        return buffer.raw[: got.value]

    def write(self, address: int, data: bytes) -> None:
        if not self._handle:
            raise MemoryBackendError("процесс не открыт")
        k32 = _k32()
        got = ctypes.c_size_t(0)
        buffer = ctypes.create_string_buffer(bytes(data), len(data))
        ok = k32.WriteProcessMemory(
            self._handle, ctypes.c_void_p(address), ctypes.byref(buffer), len(data), ctypes.byref(got)
        )
        if not ok or got.value != len(data):
            # Попробуем снять защиту страницы и повторить.
            old = wt.DWORD(0)
            if k32.VirtualProtectEx(
                self._handle, ctypes.c_void_p(address), len(data), PAGE_EXECUTE_READWRITE, ctypes.byref(old)
            ):
                ok = k32.WriteProcessMemory(
                    self._handle,
                    ctypes.c_void_p(address),
                    ctypes.byref(buffer),
                    len(data),
                    ctypes.byref(got),
                )
                k32.VirtualProtectEx(
                    self._handle, ctypes.c_void_p(address), len(data), old.value, ctypes.byref(wt.DWORD(0))
                )
        if not ok or got.value != len(data):
            _raise_win_error("записать 0x%X" % address)


class BufferBackend:
    """Бэкенд поверх словаря регионов: используется в демо-режиме и тестах."""

    name = "simulated"
    is_32bit = True

    def __init__(self, pid: int = 0, blocks: Optional[Dict[int, bytearray]] = None):
        self.pid = pid
        self.blocks: Dict[int, bytearray] = blocks if blocks is not None else {}
        self._regions: List[Region] = []
        self._rebuild()

    def _rebuild(self) -> None:
        self._regions = [Region(base=base, size=len(buf)) for base, buf in sorted(self.blocks.items())]

    def add_block(self, base: int, size: int) -> bytearray:
        buf = bytearray(size)
        self.blocks[base] = buf
        self._rebuild()
        return buf

    def regions(self) -> List[Region]:
        return list(self._regions)

    def _locate(self, address: int) -> Tuple[Optional[bytearray], int]:
        for base, buf in self.blocks.items():
            if base <= address < base + len(buf):
                return buf, address - base
        return None, 0

    def read(self, address: int, size: int) -> bytes:
        buf, offset = self._locate(address)
        if buf is None:
            return b""
        chunk = bytes(buf[offset : offset + size])
        if len(chunk) < size:
            return b""
        return chunk

    def write(self, address: int, data: bytes) -> None:
        buf, offset = self._locate(address)
        if buf is None or offset + len(data) > len(buf):
            raise MemoryBackendError("адрес 0x%X недоступен для записи" % address)
        buf[offset : offset + len(data)] = data
