"""Высокоуровневый «мозг» тулкита: attach, читы, сканер, заморозка, сохранения.

Его используют и веб-интерфейс, и CLI, поэтому здесь нет ни HTTP, ни HTML.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional

from . import cheats as cheats_mod
from . import saves as saves_mod
from . import vtypes, winapi
from .config import Config
from .memory import Backend, MemoryBackendError, Win32Backend
from .scanner import MODE_LABELS, ScanError, ScanMode, Scanner
from .sim import SimulatedGame


class TrainerError(RuntimeError):
    """Ошибка сценария работы тренера."""


class Freezer:
    """Поток, который постоянно перезаписывает «замороженные» значения."""

    def __init__(self, backend: Backend, interval: float = 0.2):
        self.backend = backend
        self.interval = float(interval)
        self._items: Dict[int, Dict[str, object]] = {}
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.errors = 0

    # -- управление --------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="rt3kit-freezer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # -- элементы ----------------------------------------------------------
    def add(self, address: int, raw: bytes, value_type: str, value, label: str = "") -> dict:
        with self._lock:
            self._items[int(address)] = {
                "address": int(address),
                "raw": raw,
                "value_type": value_type,
                "value": value,
                "label": label,
            }
        self.start()
        return self._items[int(address)]

    def remove(self, address: int) -> bool:
        with self._lock:
            return self._items.pop(int(address), None) is not None

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def items(self) -> List[dict]:
        with self._lock:
            return [
                {
                    "address": item["address"],
                    "address_hex": "0x%08X" % item["address"],
                    "value": item["value"],
                    "value_type": item["value_type"],
                    "label": item["label"],
                }
                for item in sorted(self._items.values(), key=lambda i: i["address"])
            ]

    # -- цикл --------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            with self._lock:
                items = list(self._items.values())
            for item in items:
                try:
                    self.backend.write(item["address"], item["raw"])
                except Exception:
                    self.errors += 1


class Trainer:
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()
        self.backend: Optional[Backend] = None
        self.sim: Optional[SimulatedGame] = None
        self.scanner: Optional[Scanner] = None
        self.freezer: Optional[Freezer] = None
        self.window = None
        self.events: deque = deque(maxlen=300)
        self._lock = threading.Lock()

    # -- журнал ------------------------------------------------------------
    def log(self, message: str, kind: str = "info") -> None:
        self.events.append(
            {"time": time.strftime("%H:%M:%S"), "kind": kind, "message": message}
        )

    def event_list(self) -> List[dict]:
        return list(self.events)[-100:]

    # -- состояние ---------------------------------------------------------
    @property
    def attached(self) -> bool:
        return self.backend is not None

    @property
    def simulated(self) -> bool:
        return self.sim is not None

    def status(self) -> dict:
        info: Dict[str, object] = {
            "platform": "windows" if winapi.IS_WINDOWS else "not-windows",
            "attached": self.attached,
            "simulated": self.simulated,
            "pid": getattr(self.backend, "pid", None),
            "process": getattr(self.backend, "name", None),
            "is_admin": winapi.is_admin(),
            "window": self.window.as_dict() if self.window else None,
            "input_method": self.config.get("input_method"),
            "scan": self.scanner.state() if self.scanner else None,
            "frozen": self.freezer.items() if self.freezer else [],
            "freezer_running": bool(self.freezer and self.freezer.running),
            "saves_dir": self.saves_dir(),
            "value_types": vtypes.describe(),
            "scan_modes": [
                {"name": mode.value, "label": label} for mode, label in MODE_LABELS.items()
            ],
            "events": self.event_list(),
        }
        if self.sim:
            info["sim"] = self.sim.state()
        return info

    # -- подключение -------------------------------------------------------
    def attach(self, pid: Optional[int] = None) -> dict:
        """Подключиться к настоящему процессу RT3.exe."""
        if not winapi.IS_WINDOWS:
            raise TrainerError(
                "подключение к живой игре доступно только в Windows; "
                "для проверки интерфейса запустите `rt3kit web --demo`"
            )
        winapi.enable_debug_privilege()
        if not pid:
            found = winapi.find_game_processes()
            if not found:
                raise TrainerError(
                    "процесс RT3.exe не найден. Запустите Railroad Tycoon 3 и повторите."
                )
            pid = found[0].pid
            name = found[0].name
        else:
            name = "pid %s" % pid
            for process in winapi.list_processes():
                if process.pid == pid:
                    name = process.name
                    break
        self.detach()
        backend = Win32Backend(int(pid), name=name)
        self.backend = backend
        self.scanner = Scanner(backend)
        self.freezer = Freezer(backend, interval=float(self.config.get("freeze_interval") or 0.2))
        self.window = winapi.find_game_window(int(pid))
        self.config.set("last_pid", int(pid))
        message = "подключено к %s (pid %d)" % (name, int(pid))
        if self.window:
            message += ", окно «%s»" % self.window.title
        else:
            message += ", окно игры не найдено (читы работать не будут)"
        self.log(message, "ok")
        return self.status()

    def attach_demo(self) -> dict:
        """Включить демо-режим с имитацией игры."""
        self.detach()
        self.sim = SimulatedGame()
        self.backend = self.sim.backend
        self.scanner = Scanner(self.backend)
        self.freezer = Freezer(self.backend, interval=0.2)
        self.window = None
        self.log("демо-режим: играется имитация RT3, реальная игра не затрагивается", "warn")
        return self.status()

    def detach(self) -> dict:
        if self.freezer:
            self.freezer.stop()
        if isinstance(self.backend, Win32Backend):
            self.backend.close()
        self.backend = None
        self.scanner = None
        self.freezer = None
        self.sim = None
        self.window = None
        self.log("отключено")
        return self.status()

    def _require_backend(self) -> Backend:
        if not self.backend:
            raise TrainerError("нет подключения: сначала подключитесь к игре (или включите демо)")
        return self.backend

    def find_processes(self) -> List[dict]:
        if not winapi.IS_WINDOWS:
            return []
        try:
            return [p.as_dict() for p in winapi.find_game_processes()]
        except winapi.Win32Error as exc:
            raise TrainerError(str(exc)) from exc

    # -- читы --------------------------------------------------------------
    def cheat_list(self) -> List[dict]:
        return cheats_mod.as_dicts()

    def set_input_method(self, method: str) -> dict:
        method = (method or "sendinput").strip().lower()
        if method not in ("sendinput", "postmessage", "clipboard"):
            raise TrainerError("неизвестный способ ввода: %s" % method)
        self.config.set("input_method", method)
        return {"input_method": method}

    def run_cheat(self, key: str, times: int = 1, method: Optional[str] = None) -> dict:
        cheat = cheats_mod.get(key)
        times = max(1, min(int(times), 500))
        self._require_backend()
        if self.sim is not None:
            messages = [self.sim.apply_cheat(cheat) for _ in range(times)]
            self.log("чит «%s» ×%d (демо)" % (cheat.code, times), "cheat")
            return {
                "cheat": cheat.as_dict(),
                "times": times,
                "mode": "demo",
                "message": messages[-1],
            }
        method = (method or self.config.get("input_method") or "sendinput").lower()
        if not self.window:
            self.window = winapi.find_game_window(int(self.backend.pid))
        if not self.window:
            raise TrainerError(
                "окно игры не найдено — разверните Railroad Tycoon 3 и попробуйте снова"
            )
        if method == "clipboard":
            winapi.set_clipboard("." + cheat.code)
            message = "код «%s» скопирован в буфер — вставьте его в игре после нажатия «.»" % cheat.code
            self.log(message, "cheat")
            return {"cheat": cheat.as_dict(), "times": 1, "mode": "clipboard", "message": message}

        if method == "postmessage":
            for _ in range(times):
                winapi.send_text_postmessage(self.window.hwnd, "." + cheat.code)
                winapi.post_enter(self.window.hwnd)
                time.sleep(0.15)
            message = "код «%s» отправлен в окно игры ×%d" % (cheat.code, times)
        else:
            if not winapi.focus_window(self.window.hwnd):
                self.log(
                    "не удалось вывести окно игры на передний план — переключитесь на игру вручную",
                    "warn",
                )
            for _ in range(times):
                winapi.send_text_sendinput("." + cheat.code)
                winapi.send_enter_sendinput()
                time.sleep(0.2)
            message = "код «%s» напечатан в игре ×%d" % (cheat.code, times)
        self.log(message, "cheat")
        return {"cheat": cheat.as_dict(), "times": times, "mode": method, "message": message}

    def add_money(self, amount, target: str = "company", method: Optional[str] = None) -> dict:
        amount = int(vtypes.parse_user_number(vtypes.ValueType.INT64, amount))
        if amount == 0:
            raise TrainerError("сумма не может быть нулевой")
        if amount < 0:
            raise TrainerError(
                "чит-коды умеют только прибавлять деньги; чтобы «уменьшить» баланс, "
                "используйте сканер памяти и запись значения"
            )
        cheat, times = cheats_mod.money_cheat_for(amount)
        if times > 200:
            raise TrainerError(
                "столько повторов читов многовато (%d). Возьмите сумму покрупнее "
                "или измените деньги сканером памяти" % times
            )
        if target == "player" and cheat.category != cheats_mod.CATEGORY_MONEY:
            raise TrainerError("неизвестная цель: %s" % target)
        if target == "player":
            cheat = cheats_mod.get("big dog" if amount >= 10_000_000 else "fat cat")
            times = max(1, amount // cheat.amount)
        result = self.run_cheat(cheat.key, times=times, method=method)
        result["requested"] = amount
        result["granted"] = cheat.amount * times
        result["target"] = target
        return result

    # -- сканер ------------------------------------------------------------
    def _require_scanner(self) -> Scanner:
        self._require_backend()
        if not self.scanner:
            self.scanner = Scanner(self.backend)
        return self.scanner

    def scan_first(self, value_type: str, value=None) -> dict:
        scanner = self._require_scanner()
        vt = vtypes.as_type(value_type)
        number = None if value in (None, "") else vtypes.parse_user_number(vt, value)
        stats = scanner.first_scan(vt, number)
        self.log(
            "первый скан (%s): %s"
            % (vt.value, "снимок памяти" if number is None else "найдено %d" % stats.candidates)
        )
        return {"stats": stats.as_dict(), "state": scanner.state()}

    def scan_next(self, mode: str, value=None, low=None, high=None, delta: int = 0) -> dict:
        scanner = self._require_scanner()
        stats = scanner.next_scan(mode, value=value, low=low, high=high, delta=delta)
        self.log("следующий скан (%s): %d адресов" % (mode, stats.candidates))
        return {"stats": stats.as_dict(), "state": scanner.state()}

    def scan_reset(self) -> dict:
        scanner = self._require_scanner()
        scanner.reset()
        self.log("сканер сброшен")
        return {"state": scanner.state()}

    def scan_results(self, offset: int = 0, limit: int = 100) -> dict:
        scanner = self._require_scanner()
        if scanner.count is None:
            raise TrainerError("сначала сделайте следующий скан, чтобы получить список адресов")
        total = scanner.count
        offset = max(0, int(offset))
        limit = max(1, min(int(limit), 500))
        items = []
        for candidate in scanner.candidates(offset, limit):
            value = vtypes.unpack(scanner.value_type, candidate.raw)
            items.append(
                {
                    "address": candidate.address,
                    "address_hex": "0x%08X" % candidate.address,
                    "value": value,
                    "display": vtypes.format_value(scanner.value_type, value),
                }
            )
        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "value_type": scanner.value_type.value,
            "items": items,
        }

    def peek(self, address) -> dict:
        scanner = self._require_scanner()
        addr = parse_address(address)
        value = scanner.peek(addr)
        return {
            "address": addr,
            "address_hex": "0x%08X" % addr,
            "value": value,
            "display": vtypes.format_value(scanner.value_type or vtypes.ValueType.INT32, value),
            "value_type": (scanner.value_type or vtypes.ValueType.INT32).value,
        }

    def write_value(self, address, value, value_type: Optional[str] = None) -> dict:
        scanner = self._require_scanner()
        addr = parse_address(address)
        vt = vtypes.as_type(value_type) if value_type else (scanner.value_type or vtypes.ValueType.INT32)
        number = vtypes.parse_user_number(vt, value)
        scanner.write(addr, number, vt)
        self.log("записано %s в 0x%08X" % (vtypes.format_value(vt, number), addr), "write")
        return {
            "address": addr,
            "address_hex": "0x%08X" % addr,
            "value": number,
            "value_type": vt.value,
        }

    # -- заморозка ---------------------------------------------------------
    def freeze(self, address, value, value_type: Optional[str] = None, label: str = "") -> dict:
        scanner = self._require_scanner()
        if not self.freezer:
            raise TrainerError("заморозка недоступна без подключения")
        addr = parse_address(address)
        vt = vtypes.as_type(value_type) if value_type else (scanner.value_type or vtypes.ValueType.INT32)
        number = vtypes.parse_user_number(vt, value)
        raw = vtypes.pack(vt, number)
        self.backend.write(addr, raw)
        item = self.freezer.add(addr, raw, vt.value, number, label)
        self.log("заморожено 0x%08X = %s" % (addr, vtypes.format_value(vt, number)), "freeze")
        return {
            "address": item["address"],
            "address_hex": "0x%08X" % item["address"],
            "value": number,
            "value_type": vt.value,
            "label": label,
        }

    def unfreeze(self, address=None) -> dict:
        if not self.freezer:
            return {"frozen": []}
        if address is None:
            self.freezer.clear()
            self.log("заморозка снята со всех адресов")
        else:
            self.freezer.remove(parse_address(address))
        return {"frozen": self.freezer.items()}

    def frozen(self) -> List[dict]:
        return self.freezer.items() if self.freezer else []

    # -- сохранения --------------------------------------------------------
    def saves_dir(self) -> str:
        configured = (self.config.get("saves_dir") or "").strip()
        if configured:
            return configured
        discovered = saves_mod.discover_save_dirs()
        if discovered:
            return str(discovered[0]["path"])
        return ""

    def set_saves_dir(self, path: str) -> dict:
        path = (path or "").strip().strip('"')
        if path and not Path(path).is_dir():
            raise TrainerError("папка не существует: %s" % path)
        self.config.set("saves_dir", path)
        self.log("папка сохранений: %s" % (path or "не задана"))
        return {"saves_dir": path, "discovered": saves_mod.discover_save_dirs()}

    def saves_discovery(self) -> dict:
        return {
            "saves_dir": self.saves_dir(),
            "discovered": saves_mod.discover_save_dirs(),
            "candidates": [str(p) for p in saves_mod.candidate_save_dirs()],
        }

    def _resolve_save(self, name: str) -> Path:
        if not name:
            raise TrainerError("не указан файл сохранения")
        candidate = Path(name)
        if candidate.is_file():
            return candidate
        root = self.saves_dir()
        if not root:
            raise TrainerError("папка сохранений не найдена — укажите её вручную")
        path = Path(root) / name
        if not path.is_file():
            raise TrainerError("файл не найден: %s" % path)
        return path

    def list_saves(self) -> dict:
        root = self.saves_dir()
        if not root:
            return {"saves_dir": "", "items": []}
        return {"saves_dir": root, "items": saves_mod.list_saves(Path(root))}

    def inspect_save(self, name: str) -> dict:
        path = self._resolve_save(name)
        return saves_mod.inspect_file(path)

    def backup_save(self, name: str) -> dict:
        path = self._resolve_save(name)
        backup = saves_mod.make_backup(path)
        self.log("резервная копия: %s" % backup, "ok")
        return {"path": str(path), "backup": str(backup)}

    def set_company_cash(
        self,
        name: str,
        company: str,
        amount,
        all_columns: bool = False,
        dry_run: bool = False,
    ) -> dict:
        path = self._resolve_save(name)
        result = saves_mod.set_company_cash(
            path,
            company,
            float(vtypes.parse_user_number(vtypes.ValueType.DOUBLE, amount)),
            all_columns=all_columns,
            dry_run=dry_run,
        )
        self.log(
            "деньги компании «%s» в %s: %.0f -> %.0f%s"
            % (
                result["company"],
                path.name,
                result["old_cash"],
                result["new_cash"],
                " (проверено)" if result.get("verified_cash") is not None else " (пробный прогон)",
            ),
            "write",
        )
        return result


def parse_address(value) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if not text:
        raise TrainerError("пустой адрес")
    try:
        return int(text, 16) if text.startswith("0x") else int(text, 0)
    except ValueError as exc:
        raise TrainerError("не удалось разобрать адрес %r" % value) from exc


def run_demo_backend() -> SimulatedGame:
    """Удобно для тестов."""
    return SimulatedGame()
