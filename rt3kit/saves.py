"""Работа с файлами сохранений RT3: поиск, осмотр, резервные копии, правка денег."""

from __future__ import annotations

import hashlib
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from . import savefmt


def _documents_dirs() -> List[Path]:
    home = Path.home()
    candidates = [
        home / "Documents",
        home / "Документы",
        home / "OneDrive" / "Documents",
        home / "OneDrive" / "Документы",
    ]
    up = os.environ.get("USERPROFILE")
    if up:
        base = Path(up)
        candidates += [
            base / "Documents",
            base / "Документы",
            base / "OneDrive" / "Documents",
            base / "OneDrive" / "Документы",
        ]
    public = os.environ.get("PUBLIC")
    if public:
        candidates.append(Path(public) / "Documents")
    unique: List[Path] = []
    for item in candidates:
        if item not in unique:
            unique.append(item)
    return unique


def candidate_save_dirs() -> List[Path]:
    """Где RT3 обычно держит сохранения и карты."""
    result: List[Path] = []
    for docs in _documents_dirs():
        result += [
            docs / "My Games" / "Railroad Tycoon 3",
            docs / "My Games" / "Railroad Tycoon 3" / "Saves",
            docs / "Railroad Tycoon 3",
            docs / "Railroad Tycoon 3" / "Saves",
        ]
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env)
        if not base:
            continue
        root = Path(base)
        result += [
            root / "Railroad Tycoon 3",
            root / "Railroad Tycoon 3" / "Data",
            root / "Railroad Tycoon 3" / "Saves",
            root / "Steam" / "steamapps" / "common" / "Railroad Tycoon 3",
            root / "Steam" / "steamapps" / "common" / "Railroad Tycoon 3" / "Data",
            root / "GOG Galaxy" / "Games" / "Railroad Tycoon 3",
            root / "GOG Galaxy" / "Games" / "Railroad Tycoon 3" / "Data",
        ]
    unique: List[Path] = []
    for item in result:
        if item not in unique:
            unique.append(item)
    return unique


def has_saves(directory: Path) -> bool:
    try:
        for entry in directory.iterdir():
            if entry.is_file() and entry.suffix.lower() in savefmt.SAVE_SUFFIXES:
                return True
    except OSError:
        return False
    return False


def discover_save_dirs() -> List[Dict[str, object]]:
    """Найти папки, в которых реально лежат .gms/.gmc/.gmp."""
    found = []
    for path in candidate_save_dirs():
        if path.is_dir() and has_saves(path):
            found.append({"path": str(path), "files": len(list_saves(path))})
    return found


def list_saves(directory: Path) -> List[Dict[str, object]]:
    directory = Path(directory)
    items = []
    try:
        entries = list(directory.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.is_file() or entry.suffix.lower() not in savefmt.SAVE_SUFFIXES:
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        items.append(
            {
                "name": entry.name,
                "path": str(entry),
                "size": stat.st_size,
                "modified": int(stat.st_mtime),
            }
        )
    items.sort(key=lambda item: item["modified"], reverse=True)
    return items


def backup_dir() -> Path:
    base = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / "rt3kit" / "backups"
    base.mkdir(parents=True, exist_ok=True)
    return base


def make_backup(path: Path) -> Path:
    """Копия файла рядом с оригиналом и в папке резервных копий тулкита."""
    path = Path(path)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    side = path.with_name("%s.%s.rt3kit-bak" % (path.name, stamp))
    shutil.copy2(path, side)
    also = backup_dir() / ("%s.%s.bak" % (path.name, stamp))
    try:
        shutil.copy2(path, also)
    except OSError:
        pass
    return side


def inspect_file(path: Path, with_companies: bool = True) -> Dict[str, object]:
    path = Path(path)
    data = path.read_bytes()
    version = savefmt.version_word(data)
    info: Dict[str, object] = {
        "name": path.name,
        "path": str(path),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "version": version,
        "version_label": savefmt.version_label(version),
        "source_map": savefmt.source_map(data),
        "supported": version in savefmt.VERSION_LABELS,
        "companies": [],
        "collections": 0,
        "error": None,
    }
    if with_companies:
        try:
            collections = savefmt.find_company_collections(data)
            info["collections"] = len(collections)
            info["companies"] = [
                company.as_dict()
                for collection in collections
                for company in collection.companies
            ]
        except Exception as exc:  # pragma: no cover - защитная сетка
            info["error"] = str(exc)
    return info


def set_company_cash(
    path: Path,
    company_name: str,
    amount: float,
    all_columns: bool = False,
    dry_run: bool = False,
) -> Dict[str, object]:
    """Изменить деньги компании в файле сохранения/карты.

    Всегда делает резервную копию, после записи перечитывает файл и проверяет,
    что структура коллекции осталась целой.
    """
    path = Path(path)
    original = path.read_bytes()
    collections = savefmt.find_company_collections(original)
    if not collections:
        raise savefmt.SaveFormatError(
            "в файле не найдена таблица компаний — править деньги тут нельзя"
        )
    target = None
    wanted = (company_name or "").strip().lower()
    for collection in collections:
        for company in collection.companies:
            if company.name.strip().lower() == wanted:
                target = company
                break
        if target:
            break
    if target is None:
        names = [c.name for col in collections for c in col.companies]
        raise ValueError(
            "компания %r не найдена; в файле есть: %s"
            % (company_name, ", ".join(n for n in names if n) or "(без имён)")
        )
    old_cash = target.cash
    patched = bytearray(original)
    fields = savefmt.patch_company_cash(patched, target, amount, all_columns=all_columns)
    result: Dict[str, object] = {
        "path": str(path),
        "company": target.name,
        "old_cash": round(old_cash, 2),
        "new_cash": float(amount),
        "fields_written": fields,
        "all_columns": bool(all_columns),
        "dry_run": bool(dry_run),
        "backup": None,
    }
    if dry_run:
        return result

    backup = make_backup(path)
    result["backup"] = str(backup)

    tmp = path.with_name(path.name + ".rt3kit-tmp")
    tmp.write_bytes(patched)
    try:
        shutil.move(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()

    check = savefmt.find_company_collections(path.read_bytes())
    restored = None
    for collection in check:
        for company in collection.companies:
            if company.name.strip().lower() == wanted:
                restored = company
                break
        if restored:
            break
    if restored is None:
        shutil.copy2(backup, path)
        raise savefmt.SaveFormatError(
            "после записи структура файла не читается — изменения отменены из резервной копии"
        )
    result["verified_cash"] = round(restored.cash, 2)
    return result
