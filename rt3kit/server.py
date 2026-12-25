"""Локальный веб-интерфейс RT3 Toolkit (стандартная библиотека, без зависимостей).

Запуск:  rt3kit web [--demo] [--port 8733] [--host 127.0.0.1]
Интерфейс открывается в браузере, все действия идут через JSON API.
"""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Type
from urllib.parse import parse_qs, urlparse

from .memory import MemoryBackendError
from .savefmt import SaveFormatError
from .scanner import ScanError
from .trainer import Trainer, TrainerError
from .winapi import Win32Error


INDEX_PATH = Path(__file__).parent / "webui" / "index.html"


def _message(exc: Exception) -> str:
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    return str(exc) or exc.__class__.__name__


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


#: ошибки, которые считаем «ошибкой пользователя», а не падением сервера
USER_ERRORS = (ApiError, TrainerError, Win32Error, ScanError, SaveFormatError,
               MemoryBackendError, ValueError, KeyError, OSError)


class Handler(BaseHTTPRequestHandler):
    server_version = "rt3kit/0.1"
    trainer: Trainer = None  # задаётся фабрикой

    # -- утилиты -----------------------------------------------------------
    def log_message(self, fmt, *args):  # тише в консоли
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:  # pragma: no cover
            pass

    def _json(self, payload: dict, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ApiError("тело запроса — не JSON: %s" % exc)
        if not isinstance(data, dict):
            raise ApiError("ожидался JSON-объект")
        return data

    # -- маршрутизация -----------------------------------------------------
    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                html = INDEX_PATH.read_bytes()
                self._send(200, html, "text/html; charset=utf-8")
                return
            if path == "/api/status":
                self._json({"ok": True, "data": self.trainer.status()})
                return
            if path == "/api/cheats":
                self._json({"ok": True, "data": self.trainer.cheat_list()})
                return
            if path == "/api/saves":
                self._json({"ok": True, "data": self.trainer.list_saves()})
                return
            if path == "/api/saves/discovery":
                self._json({"ok": True, "data": self.trainer.saves_discovery()})
                return
            if path == "/api/scan/results":
                offset = int(query.get("offset", ["0"])[0] or 0)
                limit = int(query.get("limit", ["100"])[0] or 100)
                self._json({"ok": True, "data": self.trainer.scan_results(offset, limit)})
                return
            if path == "/api/processes":
                self._json({"ok": True, "data": self.trainer.find_processes()})
                return
            raise ApiError("неизвестный путь: %s" % path, 404)
        except USER_ERRORS as exc:
            self._json({"ok": False, "error": _message(exc)}, getattr(exc, "status", 400))
        except Exception as exc:  # pragma: no cover - неожиданные сбои
            self._json({"ok": False, "error": "внутренняя ошибка: %s" % exc}, 500)

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._body()
            self._json({"ok": True, "data": self._dispatch(path, body)})
        except USER_ERRORS as exc:
            self._json({"ok": False, "error": _message(exc)}, getattr(exc, "status", 400))
        except Exception as exc:  # pragma: no cover
            self._json({"ok": False, "error": "внутренняя ошибка: %s" % exc}, 500)

    def _dispatch(self, path: str, body: dict):
        trainer = self.trainer
        if path == "/api/attach":
            pid = body.get("pid")
            return trainer.attach(int(pid) if pid else None)
        if path == "/api/attach_demo":
            return trainer.attach_demo()
        if path == "/api/detach":
            return trainer.detach()
        if path == "/api/config/input_method":
            return trainer.set_input_method(body.get("method") or "sendinput")
        if path == "/api/cheat":
            return trainer.run_cheat(
                body.get("key") or body.get("code") or "",
                times=int(body.get("times") or 1),
                method=body.get("method"),
            )
        if path == "/api/money":
            return trainer.add_money(
                body.get("amount") or 0,
                target=body.get("target") or "company",
                method=body.get("method"),
            )
        if path == "/api/scan/first":
            return trainer.scan_first(body.get("value_type") or "int32", body.get("value"))
        if path == "/api/scan/next":
            return trainer.scan_next(
                body.get("mode") or "exact",
                value=body.get("value"),
                low=body.get("low"),
                high=body.get("high"),
                delta=int(body.get("delta") or 0),
            )
        if path == "/api/scan/reset":
            return trainer.scan_reset()
        if path == "/api/write":
            return trainer.write_value(body.get("address"), body.get("value"), body.get("value_type"))
        if path == "/api/peek":
            return trainer.peek(body.get("address"))
        if path == "/api/freeze":
            return trainer.freeze(
                body.get("address"),
                body.get("value"),
                body.get("value_type"),
                body.get("label") or "",
            )
        if path == "/api/unfreeze":
            return trainer.unfreeze(body.get("address"))
        if path == "/api/saves/dir":
            return trainer.set_saves_dir(body.get("path") or "")
        if path == "/api/saves/inspect":
            return trainer.inspect_save(body.get("name") or "")
        if path == "/api/saves/backup":
            return trainer.backup_save(body.get("name") or "")
        if path == "/api/saves/cash":
            return trainer.set_company_cash(
                body.get("name") or "",
                body.get("company") or "",
                body.get("amount") or 0,
                all_columns=bool(body.get("all_columns")),
                dry_run=bool(body.get("dry_run")),
            )
        raise ApiError("неизвестный путь: %s" % path, 404)


def make_server(trainer: Trainer, host: str = "127.0.0.1", port: int = 8733) -> ThreadingHTTPServer:
    handler_class: Type[Handler] = type("BoundHandler", (Handler,), {"trainer": trainer})
    server = ThreadingHTTPServer((host, int(port)), handler_class)
    server.daemon_threads = True
    return server


def serve(trainer: Trainer, host: str = "127.0.0.1", port: int = 8733, open_browser: bool = True):
    server = make_server(trainer, host, port)
    url = "http://%s:%d/" % ("127.0.0.1" if host in ("0.0.0.0", "") else host, server.server_port)
    print("RT3 Toolkit: интерфейс на %s (Ctrl+C — остановить)" % url)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nостановлено")
    finally:
        server.server_close()
    return server
