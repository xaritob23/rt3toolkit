"""Демо-режим: «игрушечный» RT3 в памяти процесса.

Нужен, чтобы:
  * проверить интерфейс и сценарии без установленной игры;
  * прогнать автотесты без Windows.

Адреса здесь выдуманные (это не RT3), но структура памяти похожа:
картинка-регион, куча с деньгами компании, деньгами игрока и скоростью поезда.
"""

from __future__ import annotations

import random
import struct
from typing import Dict

from .cheats import Cheat
from .memory import BufferBackend

IMAGE_BASE = 0x00400000
IMAGE_SIZE = 4 * 1024 * 1024
HEAP_BASE = 0x10000000
HEAP_SIZE = 24 * 1024 * 1024

COMPANY_CASH_ADDR = HEAP_BASE + 0x1010
PLAYER_CASH_ADDR = HEAP_BASE + 0x1118
TRAIN_SPEED_ADDR = HEAP_BASE + 0x1200
SHARES_ADDR = HEAP_BASE + 0x1304
YEAR_ADDR = HEAP_BASE + 0x1400


class SimulatedGame:
    """Псевдо-процесс RT3 с настоящим API бэкенда памяти."""

    def __init__(self, seed: int = 1870):
        self.backend = BufferBackend(pid=4242)
        rng = random.Random(seed)
        self.backend.add_block(IMAGE_BASE, IMAGE_SIZE)
        heap = self.backend.add_block(HEAP_BASE, HEAP_SIZE)
        # «мусор», чтобы сканер не находил деньги в нулевом океане
        heap[:] = bytes(rng.getrandbits(8) for _ in range(4096)) * (HEAP_SIZE // 4096)
        self.window_title = "Railroad Tycoon 3 (демо-режим)"
        self.set_company_cash(4_500_000)
        self.set_player_cash(250_000.0)
        self.set_train_speed(96.0)
        self.set_shares(400_000)
        self.set_year(1870)
        self.unlocked_locomotives = False
        self.no_crashes = False

    # -- значения ----------------------------------------------------------
    def _write(self, address: int, value, fmt: str) -> None:
        self.backend.write(address, struct.pack(fmt, value))

    def _read(self, address: int, fmt: str):
        return struct.unpack(fmt, self.backend.read(address, struct.calcsize(fmt)))[0]

    def company_cash(self) -> float:
        return float(self._read(COMPANY_CASH_ADDR, "<i"))

    def player_cash(self) -> float:
        return float(self._read(PLAYER_CASH_ADDR, "<d"))

    def train_speed(self) -> float:
        return float(self._read(TRAIN_SPEED_ADDR, "<f"))

    def shares(self) -> int:
        return int(self._read(SHARES_ADDR, "<i"))

    def year(self) -> int:
        return int(self._read(YEAR_ADDR, "<i"))

    def set_company_cash(self, value: float) -> None:
        self._write(COMPANY_CASH_ADDR, int(value), "<i")

    def set_player_cash(self, value: float) -> None:
        self._write(PLAYER_CASH_ADDR, float(value), "<d")

    def set_train_speed(self, value: float) -> None:
        self._write(TRAIN_SPEED_ADDR, float(value), "<f")

    def set_shares(self, value: int) -> None:
        self._write(SHARES_ADDR, int(value), "<i")

    def set_year(self, value: int) -> None:
        self._write(YEAR_ADDR, int(value), "<i")

    # -- читы --------------------------------------------------------------
    def apply_cheat(self, cheat: Cheat) -> str:
        key = cheat.key.lower()
        if key == "subsidy" or key == "bailout":
            self.set_company_cash(self.company_cash() + cheat.amount)
            return "компании начислено $%s" % format(cheat.amount, ",").replace(",", " ")
        if key == "fat cat" or key == "big dog":
            self.set_player_cash(self.player_cash() + cheat.amount)
            return "игроку начислено $%s" % format(cheat.amount, ",").replace(",", " ")
        if key == "go go go":
            self.set_train_speed(self.train_speed() * 2)
            return "скорость поездов удвоена (демо)"
        if key == "trains are in my blood":
            self.unlocked_locomotives = True
            return "все локомотивы доступны (демо)"
        if key == "safety first":
            self.no_crashes = True
            return "крушения отключены (демо)"
        if key == "upgrade":
            self.set_train_speed(max(self.train_speed(), 200.0))
            return "поезда обновлены (демо)"
        return "чит «%s» принят (демо-режим, без последствий)" % cheat.code

    def state(self) -> Dict[str, object]:
        return {
            "company_cash": round(self.company_cash(), 2),
            "player_cash": round(self.player_cash(), 2),
            "train_speed": round(self.train_speed(), 2),
            "shares": self.shares(),
            "year": self.year(),
            "unlocked_locomotives": self.unlocked_locomotives,
            "no_crashes": self.no_crashes,
            "addresses": {
                "company_cash": hex(COMPANY_CASH_ADDR),
                "player_cash": hex(PLAYER_CASH_ADDR),
                "train_speed": hex(TRAIN_SPEED_ADDR),
                "shares": hex(SHARES_ADDR),
                "year": hex(YEAR_ADDR),
            },
        }
