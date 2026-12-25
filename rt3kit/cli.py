"""Командная строка RT3 Toolkit.

Примеры:
    rt3kit web --demo                 # интерфейс в браузере, имитация игры
    rt3kit web                        # интерфейс, подключение к живой игре
    rt3kit doctor                     # что найдено в системе
    rt3kit cheat bailout --times 5    # начислить компании $50 млн
    rt3kit scan --type int32 --value 4500000
    rt3kit saves list
    rt3kit saves cash --file game.gms --company "Great Republic" --amount 50000000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, saves as saves_mod, vtypes
from .trainer import Trainer, TrainerError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rt3kit",
        description="RT3 Toolkit — тренер и редактор Railroad Tycoon 3",
    )
    parser.add_argument("--version", action="version", version="rt3kit %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    web = sub.add_parser("web", help="локальный веб-интерфейс")
    web.add_argument("--host", default="127.0.0.1", help="адрес прослушивания (по умолчанию 127.0.0.1)")
    web.add_argument("--port", type=int, default=8733)
    web.add_argument("--demo", action="store_true", help="демо-режим без игры")
    web.add_argument("--no-browser", action="store_true", help="не открывать браузер")

    doctor = sub.add_parser("doctor", help="диагностика: игра, права, сохранения")
    doctor.add_argument("--demo", action="store_true")

    cheat = sub.add_parser("cheat", help="отправить чит-код в игру")
    cheat.add_argument("key", help="код или его ключ (bailout, 'go go go', …)")
    cheat.add_argument("--times", type=int, default=1)
    cheat.add_argument("--method", choices=["sendinput", "postmessage", "clipboard"])
    cheat.add_argument("--pid", type=int)

    money = sub.add_parser("money", help="начислить деньги компании или игроку")
    money.add_argument("amount", help="сумма, например 10000000 или '10m'")
    money.add_argument("--target", choices=["company", "player"], default="company")
    money.add_argument("--method", choices=["sendinput", "postmessage", "clipboard"])

    scan = sub.add_parser("scan", help="разовый поиск значения в памяти")
    scan.add_argument("--type", default="int32", dest="value_type",
                      help="int32 | uint32 | int64 | float | double")
    scan.add_argument("--value", required=True)
    scan.add_argument("--limit", type=int, default=20)
    scan.add_argument("--write", help="сразу записать новое значение по всем найденным адресам")

    saves = sub.add_parser("saves", help="сохранения: список, осмотр, копия, деньги")
    saves_sub = saves.add_subparsers(dest="saves_command")
    saves_sub.add_parser("dirs", help="найти папки с сохранениями")
    list_p = saves_sub.add_parser("list", help="список файлов")
    list_p.add_argument("--dir")
    inspect_p = saves_sub.add_parser("inspect", help="разобрать файл")
    inspect_p.add_argument("--file", required=True)
    backup_p = saves_sub.add_parser("backup", help="сделать резервную копию")
    backup_p.add_argument("--file", required=True)
    cash_p = saves_sub.add_parser("cash", help="изменить деньги компании в файле")
    cash_p.add_argument("--file", required=True)
    cash_p.add_argument("--company", required=True)
    cash_p.add_argument("--amount", required=True)
    cash_p.add_argument("--all-columns", action="store_true",
                        help="править все 11 столбцов бухгалтерской книги")
    cash_p.add_argument("--dry-run", action="store_true")

    types_p = sub.add_parser("types", help="доступные типы значений")
    types_p.set_defaults(command="types")
    return parser


def _print(message: str = "") -> None:
    print(message)


def _setup_console() -> None:
    """Русский текст в консоли не должен падать на нерусской Windows.

    На английской Windows кодировка консоли cp1252, и print("Деньги") бросает
    UnicodeEncodeError. Переключаем поток на UTF-8 (в паре с chcp 65001 в .bat)
    или, в крайнем случае, на замену непечатаемых символов.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            try:
                reconfigure(errors="replace")
            except Exception:
                pass


def cmd_web(args) -> int:
    from .server import serve

    trainer = Trainer()
    if args.demo:
        trainer.attach_demo()
    serve(trainer, host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_doctor(args) -> int:
    from . import winapi

    trainer = Trainer()
    problems = []

    def attempt(label, func, default=None):
        try:
            return func()
        except Exception as exc:  # диагностика не должна падать
            problems.append("%s: %s" % (label, exc))
            return default

    _print("RT3 Toolkit %s" % __version__)
    _print("ОС: %s (%s)" % (sys.platform, "поддерживается" if winapi.IS_WINDOWS else "только демо-режим"))
    if winapi.IS_WINDOWS:
        _print("Запуск от администратора: %s" % ("да" if winapi.is_admin() else "НЕТ (запустите от админа)"))
        _print(
            "SeDebugPrivilege: %s"
            % ("включена" if attempt("привилегии", winapi.enable_debug_privilege, False) else "нет")
        )
        processes = attempt("перечисление процессов", winapi.find_game_processes, []) or []
        if processes:
            for process in processes:
                window = winapi.find_game_window(process.pid)
                _print(
                    "Игра: %s (pid %d)%s"
                    % (
                        process.name,
                        process.pid,
                        " окно «%s»" % window.title if window else " окно не найдено",
                    )
                )
        else:
            _print("Игра: процесс RT3.exe не найден (запустите Railroad Tycoon 3)")
    _print("Папка сохранений: %s" % (attempt("поиск сохранений", trainer.saves_dir, "") or "не найдена"))
    for item in attempt("поиск сохранений", saves_mod.discover_save_dirs, []) or []:
        _print("  найдено: %s (%d файлов)" % (item["path"], item["files"]))
    _print("Конфиг: %s" % trainer.config.path)
    if problems:
        _print("")
        _print("Замечания диагностики:")
        for problem in problems:
            _print("  - %s" % problem)
    if args.demo:
        trainer.attach_demo()
        _print("Демо-режим: %s" % ("работает" if trainer.simulated else "ошибка"))
    return 0


def cmd_cheat(args) -> int:
    trainer = Trainer()
    if args.pid:
        trainer.attach(args.pid)
    else:
        trainer.attach()
    result = trainer.run_cheat(args.key, times=args.times, method=args.method)
    _print(result["message"])
    return 0


def cmd_money(args) -> int:
    trainer = Trainer()
    trainer.attach()
    amount = vtypes.parse_user_number(vtypes.ValueType.INT64, args.amount)
    result = trainer.add_money(int(amount), target=args.target, method=args.method)
    _print(result["message"])
    _print("Начислено: $%s (запрошено $%s)" % (result["granted"], result["requested"]))
    return 0


def cmd_scan(args) -> int:
    trainer = Trainer()
    trainer.attach()
    vt = vtypes.as_type(args.value_type)
    trainer.scan_first(vt.value, args.value)
    scanner = trainer.scanner
    if not scanner.addrs:
        _print("Ничего не найдено. Попробуйте другой тип значения (float/double/int64).")
        return 1
    if args.write is not None:
        number = vtypes.parse_user_number(vt, args.write)
        for address in list(scanner.addrs):
            trainer.write_value(address, number, vt.value)
        _print("Записано %s по %d адресам." % (number, len(scanner.addrs)))
        return 0
    _print("Найдено адресов: %d" % len(scanner.addrs))
    for candidate in scanner.candidates(0, args.limit):
        _print(
            "  0x%08X = %s"
            % (candidate.address, vtypes.format_value(vt, vtypes.unpack(vt, candidate.raw)))
        )
    if len(scanner.addrs) > args.limit:
        _print("  ... и ещё %d" % (len(scanner.addrs) - args.limit))
    _print("Подсказка: измените значение в игре и повторите поиск через веб-интерфейс (вкладка «Сканер»).")
    return 0


def cmd_saves(args) -> int:
    command = args.saves_command
    if command in (None, "dirs"):
        for item in saves_mod.discover_save_dirs():
            _print("%s — %d файлов" % (item["path"], item["files"]))
        if not saves_mod.discover_save_dirs():
            _print("Папки с сохранениями не найдены. Укажите путь вручную:")
            for path in saves_mod.candidate_save_dirs()[:8]:
                _print("  %s" % path)
        return 0
    if command == "list":
        root = Path(args.dir) if args.dir else None
        if root is None:
            found = saves_mod.discover_save_dirs()
            root = Path(found[0]["path"]) if found else None
        if root is None:
            _print("Папка не найдена, укажите --dir")
            return 1
        for item in saves_mod.list_saves(root):
            _print("%8.1f МБ  %s  %s" % (item["size"] / 1048576, item["name"], item["path"]))
        return 0
    if command == "inspect":
        info = saves_mod.inspect_file(Path(args.file))
        _print("Файл: %s" % info["name"])
        _print("Размер: %d байт" % info["size"])
        _print("Версия: %s — %s" % (info["version"], info["version_label"]))
        _print("Карта-источник: %s" % (info["source_map"] or "—"))
        _print("sha256: %s" % info["sha256"])
        _print("Коллекций компаний: %s" % info["collections"])
        for company in info["companies"]:
            _print(
                "  [%d] %-32s деньги: %s%s"
                % (
                    company["slot"],
                    company["name"] or "(без имени)",
                    format(company["cash"], ",.0f").replace(",", " "),
                    "" if company["active"] else "  (ликвидирована)",
                )
            )
        return 0
    if command == "backup":
        backup = saves_mod.make_backup(Path(args.file))
        _print("Резервная копия: %s" % backup)
        return 0
    if command == "cash":
        result = saves_mod.set_company_cash(
            Path(args.file),
            args.company,
            float(vtypes.parse_user_number(vtypes.ValueType.DOUBLE, args.amount)),
            all_columns=args.all_columns,
            dry_run=args.dry_run,
        )
        _print(
            "Компания «%s»: %s → %s%s"
            % (
                result["company"],
                format(result["old_cash"], ",.0f").replace(",", " "),
                format(result["new_cash"], ",.0f").replace(",", " "),
                " (пробный прогон)" if result["dry_run"] else "",
            )
        )
        if result.get("backup"):
            _print("Резервная копия: %s" % result["backup"])
        if result.get("verified_cash") is not None:
            _print("Проверка после записи: %s" % format(result["verified_cash"], ",.0f").replace(",", " "))
        return 0
    _print("Неизвестная команда сохранений")
    return 1


def cmd_types(args) -> int:
    for item in vtypes.describe():
        _print("%-8s %s" % (item["name"], item["label"]))
    return 0


def main(argv=None) -> int:
    _setup_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    command = getattr(args, "command", None)
    if command is None:
        parser.print_help()
        return 0
    handlers = {
        "web": cmd_web,
        "doctor": cmd_doctor,
        "cheat": cmd_cheat,
        "money": cmd_money,
        "scan": cmd_scan,
        "saves": cmd_saves,
        "types": cmd_types,
    }
    try:
        return handlers[command](args)
    except (TrainerError, ValueError, KeyError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print("Ошибка: %s" % message, file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
