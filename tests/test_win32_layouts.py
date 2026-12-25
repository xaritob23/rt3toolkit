"""Проверки ctypes-структур Win32.

Абсолютные размеры совпадают с Windows (там DWORD/LONG — 4 байта, а на Linux
ctypes.wintypes.DWORD = c_ulong = 8 байт), поэтому точные раскладки
проверяются только на Windows — в CI это windows-latest. На остальных ОС
проверяем, что все нужные поля вообще описаны.
"""

import ctypes

import pytest

from rt3kit import memory, winapi

IS_64 = ctypes.sizeof(ctypes.c_void_p) == 8
windows_only = pytest.mark.skipif(not winapi.IS_WINDOWS, reason="раскладка проверяется только на Windows")


@windows_only
def test_input_struct_size():
    # sizeof(INPUT) == 40 на x64 и 28 на x86
    assert ctypes.sizeof(winapi._INPUT) == (40 if IS_64 else 28)


@windows_only
def test_keybdinput_layout():
    assert winapi._KEYBDINPUT.wScan.offset == 2
    assert winapi._KEYBDINPUT.dwFlags.offset == 4
    assert winapi._KEYBDINPUT.dwExtraInfo.offset == (16 if IS_64 else 12)


@windows_only
def test_processentry32w_layout():
    entry = winapi._PROCESSENTRY32W
    assert entry.th32ProcessID.offset == 8
    assert entry.szExeFile.offset == (44 if IS_64 else 36)


@windows_only
def test_memory_basic_information_size():
    struct_cls = memory._MemoryBasicInformation if IS_64 else memory._MemoryBasicInformation32
    assert ctypes.sizeof(struct_cls) == (48 if IS_64 else 28)
    # Win64: Base 0, AllocationBase 8, AllocationProtect 16, RegionSize 24,
    #        State 32, Protect 36, Type 40; Win32: 0, 4, 8, 12, 16, 20, 24
    assert struct_cls.BaseAddress.offset == 0
    assert struct_cls.AllocationBase.offset == ctypes.sizeof(ctypes.c_void_p)
    assert struct_cls.RegionSize.offset == (24 if IS_64 else 12)
    assert struct_cls.State.offset == (32 if IS_64 else 16)
    assert struct_cls.Protect.offset == (36 if IS_64 else 20)
    assert struct_cls.Type.offset == (40 if IS_64 else 24)


def test_structures_have_required_fields():
    assert [name for name, _ in winapi._INPUT._fields_] == ["type", "u"]
    assert [name for name, _ in winapi._KEYBDINPUT._fields_] == [
        "wVk", "wScan", "dwFlags", "time", "dwExtraInfo"
    ]
    assert "szExeFile" in dict(winapi._PROCESSENTRY32W._fields_)
    for struct in (memory._MemoryBasicInformation, memory._MemoryBasicInformation32):
        fields = dict(struct._fields_)
        for name in ("BaseAddress", "AllocationBase", "RegionSize", "State", "Protect", "Type"):
            assert name in fields


def test_is_game_process_name():
    assert winapi.is_game_process_name("RT3.exe")
    assert winapi.is_game_process_name("rt3_dx.exe")
    assert winapi.is_game_process_name("Railroad Tycoon 3.exe")
    assert not winapi.is_game_process_name("explorer.exe")


def test_windows_only_functions_refuse_on_other_platforms():
    if winapi.IS_WINDOWS:
        pytest.skip("на Windows проверять нечего")
    with pytest.raises(winapi.Win32Error):
        winapi.list_processes()
    with pytest.raises(winapi.Win32Error):
        winapi.send_text_sendinput("x")
    with pytest.raises(memory.MemoryBackendError):
        memory.Win32Backend(1234)
