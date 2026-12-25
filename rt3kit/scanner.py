"""Сканер памяти в стиле Cheat Engine, но заточенный под RT3.

Работает без жёстко прописанных адресов: вы вводите то, что видите в игре
(например, деньги компании), а сканер находит, где это лежит в памяти.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, List, Optional, Sequence, Tuple

from . import vtypes
from .memory import Backend, Region


class ScanError(RuntimeError):
    """Ошибка сценария сканирования."""


class ScanMode(str, Enum):
    EXACT = "exact"
    UNKNOWN = "unknown"
    CHANGED = "changed"
    UNCHANGED = "unchanged"
    INCREASED = "increased"
    DECREASED = "decreased"
    BIGGER = "bigger"
    SMALLER = "smaller"
    RANGE = "range"


MODE_LABELS = {
    ScanMode.EXACT: "равно значению",
    ScanMode.UNKNOWN: "неизвестное начальное значение",
    ScanMode.CHANGED: "изменилось",
    ScanMode.UNCHANGED: "не изменилось",
    ScanMode.INCREASED: "увеличилось",
    ScanMode.DECREASED: "уменьшилось",
    ScanMode.BIGGER: "больше чем",
    ScanMode.SMALLER: "меньше чем",
    ScanMode.RANGE: "в диапазоне",
}

#: сколько значений максимум держим в списке результатов
DEFAULT_MAX_RESULTS = 500_000
#: сколько байт максимум снимаем в «снимок» для неизвестного сканирования
DEFAULT_SNAPSHOT_LIMIT = 640 * 1024 * 1024
#: максимальный размер одного чтения
_CHUNK = 4 * 1024 * 1024


@dataclass
class ScanStats:
    mode: str
    value_type: str
    candidates: int
    scanned_bytes: int = 0
    regions: int = 0
    truncated: bool = False
    elapsed: float = 0.0
    previous_candidates: Optional[int] = None

    def as_dict(self) -> dict:
        return {
            "mode": self.mode,
            "value_type": self.value_type,
            "candidates": self.candidates,
            "scanned_bytes": self.scanned_bytes,
            "regions": self.regions,
            "truncated": self.truncated,
            "elapsed": round(self.elapsed, 3),
            "previous_candidates": self.previous_candidates,
        }


@dataclass
class Candidate:
    address: int
    raw: bytes


@dataclass
class _Snapshot:
    blocks: List[Tuple[int, bytes]] = field(default_factory=list)
    bytes: int = 0


class Scanner:
    """Многошаговый поиск значения в памяти процесса."""

    def __init__(
        self,
        backend: Backend,
        max_results: int = DEFAULT_MAX_RESULTS,
        snapshot_limit: int = DEFAULT_SNAPSHOT_LIMIT,
    ):
        self.backend = backend
        self.max_results = int(max_results)
        self.snapshot_limit = int(snapshot_limit)
        self.reset()

    # -- состояние ---------------------------------------------------------
    def reset(self) -> None:
        self.value_type: Optional[vtypes.ValueType] = None
        self.mode: Optional[ScanMode] = None
        self.addrs: Optional[List[int]] = None
        self._prev_uniform: Optional[bytes] = None
        self._prev_blob: Optional[bytes] = None
        self._snapshot: Optional[_Snapshot] = None
        self.stats: Optional[ScanStats] = None
        self.history: List[dict] = []

    @property
    def count(self) -> Optional[int]:
        """Количество найденных адресов; None — «ещё не сужали» (снимок)."""
        if self.addrs is not None:
            return len(self.addrs)
        if self._snapshot is not None:
            return None
        return 0

    def state(self) -> dict:
        return {
            "active": self.value_type is not None,
            "value_type": self.value_type.value if self.value_type else None,
            "mode": self.mode.value if self.mode else None,
            "candidates": self.count,
            "stats": self.stats.as_dict() if self.stats else None,
            "history": self.history[-10:],
        }

    # -- чтение ------------------------------------------------------------
    def _require_type(self) -> Tuple[vtypes.ValueType, int]:
        if self.value_type is None:
            raise ScanError("сначала выполните первый скан")
        return self.value_type, vtypes.size(self.value_type)

    def _read_values(self, addrs: Sequence[int]) -> List[Tuple[int, bytes]]:
        """Прочитать значения по списку адресов, группируя чтения по регионам."""
        if self.value_type is None:
            raise ScanError("тип значения не задан")
        vsize = vtypes.size(self.value_type)
        out: List[Tuple[int, bytes]] = []
        ordered = sorted(addrs)
        i = 0
        n = len(ordered)
        while i < n:
            start = ordered[i]
            j = i
            while j + 1 < n and ordered[j + 1] - start + vsize <= _CHUNK:
                j += 1
            length = ordered[j] - start + vsize
            data = self.backend.read(start, length)
            if data:
                for k in range(i, j + 1):
                    off = ordered[k] - start
                    if off + vsize <= len(data):
                        out.append((ordered[k], data[off : off + vsize]))
            i = j + 1
        return out

    def _iter_region_buffers(self, regions: Optional[Iterable[Region]] = None) -> Iterable[Tuple[Region, bytes]]:
        regs = list(regions) if regions is not None else self.backend.regions()
        for region in regs:
            offset = 0
            while offset < region.size:
                length = min(_CHUNK, region.size - offset)
                data = self.backend.read(region.base + offset, length)
                if data:
                    yield Region(region.base + offset, len(data)), data
                offset += length

    # -- первый скан -------------------------------------------------------
    def first_scan(
        self,
        value_type,
        value=None,
        regions: Optional[Sequence[Region]] = None,
    ) -> ScanStats:
        vt = vtypes.as_type(value_type)
        self.reset()
        self.value_type = vt
        started = time.time()
        vsize = vtypes.size(vt)
        scanned = 0
        region_count = 0
        truncated = False

        if value is None:
            # снимок «как есть»: понадобится для changed/unchanged и т.п.
            self.mode = ScanMode.UNKNOWN
            snapshot = _Snapshot()
            for region, data in self._iter_region_buffers(regions):
                if snapshot.bytes + len(data) > self.snapshot_limit:
                    break
                snapshot.blocks.append((region.base, data))
                snapshot.bytes += len(data)
                scanned += len(data)
                region_count += 1
            if not snapshot.blocks:
                raise ScanError("не удалось прочитать память процесса")
            self._snapshot = snapshot
            self.addrs = None
            stats = ScanStats(
                mode=self.mode.value,
                value_type=vt.value,
                candidates=-1,
                scanned_bytes=scanned,
                regions=region_count,
                elapsed=time.time() - started,
            )
            self.stats = stats
            self._log(stats)
            return stats

        needle = vtypes.pack(vt, vtypes.parse_user_number(vt, value))
        self.mode = ScanMode.EXACT
        found: List[int] = []
        for region, data in self._iter_region_buffers(regions):
            scanned += len(data)
            region_count += 1
            pos = data.find(needle)
            while pos != -1:
                found.append(region.base + pos)
                if len(found) > self.max_results:
                    truncated = True
                    break
                pos = data.find(needle, pos + 1)
            if truncated:
                break
        if truncated:
            found = found[: self.max_results]
        self.addrs = found
        self._prev_uniform = needle
        self._prev_blob = None
        stats = ScanStats(
            mode=self.mode.value,
            value_type=vt.value,
            candidates=len(found),
            scanned_bytes=scanned,
            regions=region_count,
            truncated=truncated,
            elapsed=time.time() - started,
        )
        self.stats = stats
        self._log(stats)
        return stats

    # -- следующие сканы ---------------------------------------------------
    def next_scan(
        self,
        mode,
        value=None,
        low=None,
        high=None,
        delta: int = 0,
    ) -> ScanStats:
        vt, vsize = self._require_type()
        mode = ScanMode(mode)
        if mode in (ScanMode.UNKNOWN,):
            raise ScanError("неизвестное значение задаётся только на первом скане")
        started = time.time()
        truncated = False
        target = None
        if mode in (ScanMode.EXACT, ScanMode.BIGGER, ScanMode.SMALLER):
            if value is None:
                raise ScanError("для этого режима нужно значение")
            target = vtypes.parse_user_number(vt, value)
        if mode is ScanMode.RANGE:
            if low is None or high is None:
                raise ScanError("для диапазона нужны границы")
            low = vtypes.parse_user_number(vt, low)
            high = vtypes.parse_user_number(vt, high)
        previous_candidates = self.count

        def keep(prev_raw: bytes, cur_raw: bytes) -> bool:
            if mode is ScanMode.EXACT:
                return vtypes.unpack(vt, cur_raw) == target
            if mode is ScanMode.CHANGED:
                return cur_raw != prev_raw
            if mode is ScanMode.UNCHANGED:
                return cur_raw == prev_raw
            prev_value = vtypes.unpack(vt, prev_raw)
            cur_value = vtypes.unpack(vt, cur_raw)
            if mode is ScanMode.INCREASED:
                return cur_value > prev_value + delta
            if mode is ScanMode.DECREASED:
                return cur_value < prev_value - delta
            if mode is ScanMode.BIGGER:
                return cur_value > target
            if mode is ScanMode.SMALLER:
                return cur_value < target
            if mode is ScanMode.RANGE:
                return low <= cur_value <= high
            return False

        new_addrs: List[int] = []
        new_prev: List[bytes] = []
        scanned = 0
        region_count = 0

        if self.addrs is None:
            snapshot = self._snapshot
            if snapshot is None:
                raise ScanError("нет данных предыдущего скана")
            step = max(vsize, 4) if vsize >= 4 else vsize
            for base, old in snapshot.blocks:
                cur = self.backend.read(base, len(old))
                if not cur:
                    continue
                scanned += len(cur)
                region_count += 1
                limit = min(len(old), len(cur)) - vsize
                for off in range(0, limit + 1, step):
                    old_raw = old[off : off + vsize]
                    cur_raw = cur[off : off + vsize]
                    if keep(old_raw, cur_raw):
                        new_addrs.append(base + off)
                        new_prev.append(cur_raw)
                        if len(new_addrs) > self.max_results:
                            truncated = True
                            break
                if truncated:
                    break
            # снимок больше не нужен: дальше работаем по списку адресов
            self._snapshot = None
        else:
            prev_by_addr = self._prev_map()
            pairs = self._read_values(self.addrs)
            scanned = sum(len(raw) for _addr, raw in pairs)
            region_count = len(pairs) and 1 or 0
            for addr, cur_raw in pairs:
                prev_raw = prev_by_addr.get(addr)
                if prev_raw is None:
                    continue
                if keep(prev_raw, cur_raw):
                    new_addrs.append(addr)
                    new_prev.append(cur_raw)
                    if len(new_addrs) > self.max_results:
                        truncated = True
                        break

        if truncated:
            new_addrs = new_addrs[: self.max_results]
            new_prev = new_prev[: self.max_results]
        self.addrs = new_addrs
        self._prev_uniform = None
        self._prev_blob = b"".join(new_prev)
        self.mode = mode
        stats = ScanStats(
            mode=mode.value,
            value_type=vt.value,
            candidates=len(new_addrs),
            scanned_bytes=scanned,
            regions=region_count,
            truncated=truncated,
            elapsed=time.time() - started,
            previous_candidates=previous_candidates,
        )
        self.stats = stats
        self._log(stats)
        return stats

    def _prev_map(self) -> dict:
        if self.addrs is None:
            return {}
        vsize = vtypes.size(self.value_type)
        if self._prev_uniform is not None:
            return {addr: self._prev_uniform for addr in self.addrs}
        if self._prev_blob is None:
            return {}
        blob = self._prev_blob
        return {
            addr: blob[i * vsize : (i + 1) * vsize]
            for i, addr in enumerate(self.addrs)
            if (i + 1) * vsize <= len(blob)
        }

    def _log(self, stats: ScanStats) -> None:
        self.history.append(stats.as_dict())

    # -- результаты --------------------------------------------------------
    def candidates(self, offset: int = 0, limit: int = 100) -> List[Candidate]:
        if self.addrs is None:
            raise ScanError("список адресов ещё не сформирован — сделайте следующий скан")
        chunk = self.addrs[offset : offset + limit]
        values = self._read_values(chunk)
        by_addr = {addr: raw for addr, raw in values}
        return [Candidate(address=a, raw=by_addr[a]) for a in chunk if a in by_addr]

    def peek(self, address: int):
        vt = self.value_type or vtypes.ValueType.INT32
        vsize = vtypes.size(vt)
        data = self.backend.read(int(address), vsize)
        if len(data) < vsize:
            raise ScanError("по адресу 0x%X ничего не прочитать" % int(address))
        return vtypes.unpack(vt, data)

    def write(self, address: int, value=None, value_type=None) -> None:
        vt = vtypes.as_type(value_type) if value_type else self.value_type
        if vt is None:
            raise ScanError("не задан тип значения")
        if value is None:
            raise ScanError("не задано значение")
        number = vtypes.parse_user_number(vt, value)
        self.backend.write(int(address), vtypes.pack(vt, number))
