"""Тонкая обёртка над Win32: процессы, окна, эмуляция клавиатуры.

Важно: RT3 — 32-битная игра, а Python чаще 64-битный. Поэтому у каждой
Win32-функции объявлены argtypes/restype: без этого ctypes усекает 64-битные
указатели и дескрипторы до int и всё ломается.

Всё, что здесь есть, осмысленно только в Windows. На других ОС функции
бросают Win32Error с понятным текстом, чтобы демо-режим и тесты работали.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
import time
from dataclasses import dataclass
from typing import List, Optional

IS_WINDOWS = sys.platform.startswith("win")

#: имена процессов, которые считаем игрой
GAME_PROCESS_NAMES = ("rt3.exe", "railroadtycoon3.exe", "railroad tycoon 3.exe")

_LPVOID = ctypes.c_void_p
_SIZE_T = ctypes.c_size_t
#: ULONG_PTR для текущей разрядности Python
_ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class Win32Error(RuntimeError):
    """Ошибка вызова Win32 API."""


def require_windows(what: str = "эта функция") -> None:
    if not IS_WINDOWS:
        raise Win32Error(
            "%s работает только в Windows (сейчас %s). "
            "Для проверки интерфейса запустите: rt3kit web --demo" % (what, sys.platform)
        )


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str

    def as_dict(self) -> dict:
        return {"pid": self.pid, "name": self.name}


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    title: str

    def as_dict(self) -> dict:
        return {"hwnd": self.hwnd, "pid": self.pid, "title": self.title}


# ---------------------------------------------------------------------------
# библиотеки и прототипы
# ---------------------------------------------------------------------------

_k32 = None
_u32 = None
_advapi = None


def k32():
    global _k32
    if _k32 is None:
        require_windows("работа с процессами")
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        dll.GetCurrentProcess.restype = wt.HANDLE
        dll.GetCurrentThreadId.restype = wt.DWORD
        dll.CloseHandle.argtypes = [wt.HANDLE]
        dll.CloseHandle.restype = wt.BOOL
        dll.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        dll.CreateToolhelp32Snapshot.restype = wt.HANDLE
        dll.Process32FirstW.argtypes = [wt.HANDLE, _LPVOID]
        dll.Process32FirstW.restype = wt.BOOL
        dll.Process32NextW.argtypes = [wt.HANDLE, _LPVOID]
        dll.Process32NextW.restype = wt.BOOL
        dll.GlobalAlloc.argtypes = [wt.UINT, _SIZE_T]
        dll.GlobalAlloc.restype = wt.HGLOBAL
        dll.GlobalLock.argtypes = [wt.HGLOBAL]
        dll.GlobalLock.restype = _LPVOID
        dll.GlobalUnlock.argtypes = [wt.HGLOBAL]
        dll.GlobalUnlock.restype = wt.BOOL
        _k32 = dll
    return _k32


def u32():
    global _u32
    if _u32 is None:
        require_windows("работа с окнами")
        dll = ctypes.WinDLL("user32", use_last_error=True)
        dll.EnumWindows.argtypes = [_LPVOID, wt.LPARAM]
        dll.EnumWindows.restype = wt.BOOL
        dll.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        dll.GetWindowThreadProcessId.restype = wt.DWORD
        dll.GetWindowTextLengthW.argtypes = [wt.HWND]
        dll.GetWindowTextLengthW.restype = ctypes.c_int
        dll.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        dll.GetWindowTextW.restype = ctypes.c_int
        dll.IsWindowVisible.argtypes = [wt.HWND]
        dll.IsWindowVisible.restype = wt.BOOL
        dll.IsIconic.argtypes = [wt.HWND]
        dll.IsIconic.restype = wt.BOOL
        dll.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        dll.ShowWindow.restype = wt.BOOL
        dll.GetForegroundWindow.restype = wt.HWND
        dll.BringWindowToTop.argtypes = [wt.HWND]
        dll.BringWindowToTop.restype = wt.BOOL
        dll.SetForegroundWindow.argtypes = [wt.HWND]
        dll.SetForegroundWindow.restype = wt.BOOL
        dll.SetFocus.argtypes = [wt.HWND]
        dll.SetFocus.restype = wt.HWND
        dll.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
        dll.AttachThreadInput.restype = wt.BOOL
        dll.SendInput.argtypes = [wt.UINT, _LPVOID, ctypes.c_int]
        dll.SendInput.restype = wt.UINT
        dll.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        dll.PostMessageW.restype = wt.BOOL
        dll.OpenClipboard.argtypes = [wt.HWND]
        dll.OpenClipboard.restype = wt.BOOL
        dll.EmptyClipboard.restype = wt.BOOL
        dll.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
        dll.SetClipboardData.restype = wt.HANDLE
        dll.CloseClipboard.restype = wt.BOOL
        _u32 = dll
    return _u32


def advapi():
    global _advapi
    if _advapi is None:
        require_windows("настройка привилегий")
        dll = ctypes.WinDLL("advapi32", use_last_error=True)
        dll.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
        dll.OpenProcessToken.restype = wt.BOOL
        dll.LookupPrivilegeValueW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, _LPVOID]
        dll.LookupPrivilegeValueW.restype = wt.BOOL
        dll.AdjustTokenPrivileges.argtypes = [
            wt.HANDLE, wt.BOOL, _LPVOID, wt.DWORD, _LPVOID, _LPVOID
        ]
        dll.AdjustTokenPrivileges.restype = wt.BOOL
        _advapi = dll
    return _advapi


def _error(action: str) -> Win32Error:
    return Win32Error(
        "%s: код Windows %d. Запустите RT3 Toolkit от имени администратора: "
        "start-admin.bat" % (action, ctypes.get_last_error())
    )


# ---------------------------------------------------------------------------
# привилегии
# ---------------------------------------------------------------------------

SE_PRIVILEGE_ENABLED = 0x00000002
TOKEN_ADJUST_PRIVILEGES = 0x0020
TOKEN_QUERY = 0x0008


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", wt.DWORD)]


class _TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wt.DWORD), ("Privileges", _LUID_AND_ATTRIBUTES * 1)]


def enable_debug_privilege() -> bool:
    """Включить SeDebugPrivilege (нужна для чужих процессов)."""
    require_windows("включение SeDebugPrivilege")
    api = advapi()
    kernel = k32()
    token = wt.HANDLE()
    if not api.OpenProcessToken(
        kernel.GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, ctypes.byref(token)
    ):
        return False
    try:
        luid = _LUID()
        if not api.LookupPrivilegeValueW(None, "SeDebugPrivilege", ctypes.byref(luid)):
            return False
        privileges = _TOKEN_PRIVILEGES()
        privileges.PrivilegeCount = 1
        privileges.Privileges[0].Luid = luid
        privileges.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED
        if not api.AdjustTokenPrivileges(
            token, False, ctypes.byref(privileges), 0, None, None
        ):
            return False
        # AdjustTokenPrivileges умеет «успешно» вернуть FALSE-эквивалент: проверяем код
        return ctypes.get_last_error() in (0, 1300)  # 1300 = ERROR_NOT_ALL_ASSIGNED
    finally:
        kernel.CloseHandle(token)


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # pragma: no cover
        return False


# ---------------------------------------------------------------------------
# процессы
# ---------------------------------------------------------------------------

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", _ULONG_PTR),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


def list_processes() -> List[ProcessInfo]:
    """Список процессов через Toolhelp32."""
    require_windows("перечисление процессов")
    kernel = k32()
    snapshot = kernel.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or int(snapshot) == INVALID_HANDLE_VALUE:
        raise _error("CreateToolhelp32Snapshot")
    result: List[ProcessInfo] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        if not kernel.Process32FirstW(snapshot, ctypes.byref(entry)):
            return result
        while True:
            result.append(ProcessInfo(pid=int(entry.th32ProcessID), name=entry.szExeFile))
            if not kernel.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel.CloseHandle(snapshot)
    return result


def is_game_process_name(name: str) -> bool:
    low = (name or "").strip().lower()
    if low in GAME_PROCESS_NAMES:
        return True
    return low.startswith("rt3") or "railroad tycoon" in low


def find_game_processes() -> List[ProcessInfo]:
    return [p for p in list_processes() if is_game_process_name(p.name)]


# ---------------------------------------------------------------------------
# окна
# ---------------------------------------------------------------------------

_WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM) if IS_WINDOWS else None


def list_windows(pid: Optional[int] = None) -> List[WindowInfo]:
    require_windows("перечисление окон")
    user = u32()
    found: List[WindowInfo] = []

    def _callback(hwnd, _lparam):
        owner = wt.DWORD(0)
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if pid is not None and int(owner.value) != int(pid):
            return True
        length = user.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user.GetWindowTextW(hwnd, buffer, length + 1)
        if not user.IsWindowVisible(hwnd):
            return True
        found.append(WindowInfo(hwnd=int(hwnd), pid=int(owner.value), title=buffer.value))
        return True

    user.EnumWindows(_WNDENUMPROC(_callback), 0)
    return found


def find_game_window(pid: Optional[int] = None) -> Optional[WindowInfo]:
    windows = list_windows(pid)
    for window in windows:
        if "railroad tycoon" in window.title.lower():
            return window
    for window in windows:
        if pid is not None:
            return window
    return None


SW_RESTORE = 9


def focus_window(hwnd: int) -> bool:
    """Вывести окно игры на передний план (нужно для SendInput)."""
    require_windows("фокус окна")
    user = u32()
    kernel = k32()
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, SW_RESTORE)
    if int(user.GetForegroundWindow() or 0) == int(hwnd):
        return True
    target_thread = user.GetWindowThreadProcessId(hwnd, None)
    current_thread = kernel.GetCurrentThreadId()
    attached = False
    if target_thread and target_thread != current_thread:
        attached = bool(user.AttachThreadInput(current_thread, target_thread, True))
    try:
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
        user.SetFocus(hwnd)
    finally:
        if attached:
            user.AttachThreadInput(current_thread, target_thread, False)
    time.sleep(0.05)
    return int(user.GetForegroundWindow() or 0) == int(hwnd)


# ---------------------------------------------------------------------------
# эмуляция клавиатуры
# ---------------------------------------------------------------------------

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
WM_CHAR = 0x0102
VK_RETURN = 0x0D


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


def _send_inputs(events: List["_INPUT"]) -> None:
    user = u32()
    array = (_INPUT * len(events))(*events)
    sent = user.SendInput(len(events), ctypes.byref(array), ctypes.sizeof(_INPUT))
    if int(sent) != len(events):
        raise _error("SendInput")


def _unicode_event(ch: str, keyup: bool) -> "_INPUT":
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if keyup else 0)
    item = _INPUT()
    item.type = INPUT_KEYBOARD
    item.u.ki = _KEYBDINPUT(0, ord(ch), flags, 0, 0)
    return item


def send_text_sendinput(text: str, delay: float = 0.012) -> None:
    """Напечатать текст в активное окно через SendInput (Unicode)."""
    require_windows("эмуляция клавиатуры")
    events: List[_INPUT] = []
    for ch in text:
        events.append(_unicode_event(ch, False))
        events.append(_unicode_event(ch, True))
    _send_inputs(events)
    time.sleep(delay * max(1, len(text)))


def send_enter_sendinput() -> None:
    """Нажать Enter через SendInput."""
    require_windows("эмуляция клавиатуры")
    events: List[_INPUT] = []
    for keyup in (False, True):
        item = _INPUT()
        item.type = INPUT_KEYBOARD
        item.u.ki = _KEYBDINPUT(VK_RETURN, 0, KEYEVENTF_KEYUP if keyup else 0, 0, 0)
        events.append(item)
    _send_inputs(events)
    time.sleep(0.01)


def send_text_postmessage(hwnd: int, text: str, delay: float = 0.02) -> None:
    """Напечатать текст в окно сообщениями WM_CHAR (без захвата фокуса)."""
    require_windows("эмуляция клавиатуры")
    user = u32()
    for ch in text:
        if not user.PostMessageW(hwnd, WM_CHAR, ord(ch), 1):
            raise _error("PostMessage WM_CHAR")
        time.sleep(delay)


def post_enter(hwnd: int) -> None:
    require_windows("эмуляция клавиатуры")
    user = u32()
    user.PostMessageW(hwnd, WM_CHAR, VK_RETURN, 1)
    time.sleep(0.02)


def set_clipboard(text: str) -> None:
    """Положить текст в буфер обмена (запасной вариант «ввести вручную»)."""
    require_windows("буфер обмена")
    user = u32()
    kernel = k32()
    if not user.OpenClipboard(None):
        raise _error("OpenClipboard")
    try:
        user.EmptyClipboard()
        data = (text + "\0").encode("utf-16-le")
        GMEM_MOVEABLE = 0x0042
        handle = kernel.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise _error("GlobalAlloc")
        pointer = kernel.GlobalLock(handle)
        if not pointer:
            raise _error("GlobalLock")
        ctypes.memmove(pointer, data, len(data))
        kernel.GlobalUnlock(handle)
        CF_UNICODETEXT = 13
        if not user.SetClipboardData(CF_UNICODETEXT, handle):
            raise _error("SetClipboardData")
    finally:
        user.CloseClipboard()
