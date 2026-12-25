"""Небольшой файл настроек (%APPDATA%/rt3kit/config.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    "saves_dir": "",
    "input_method": "sendinput",  # sendinput | postmessage | clipboard
    "last_pid": 0,
    "freeze_interval": 0.2,
}


def app_dir() -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / "rt3kit"
    return Path.home() / ".config" / "rt3kit"


def config_path() -> Path:
    return app_dir() / "config.json"


class Config:
    def __init__(self, path: Path = None):
        self.path = Path(path) if path else config_path()
        self.data: Dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key in DEFAULTS:
                    self.data[key] = value

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def get(self, key: str, default=None):
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()
