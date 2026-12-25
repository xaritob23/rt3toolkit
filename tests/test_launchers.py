"""Запускаторы .bat: ASCII + CRLF + целые метки.

cmd.exe читает пакетный файл в кодовой странице консоли. Если в .bat лежит
UTF-8 кириллица или LF вместо CRLF, Windows начинает выполнять слова из
сообщений как команды ("'Вускай' is not recognized as an internal command").
Эти тесты не дают такому вернуться.
"""

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BAT_FILES = ["start.bat", "start-admin.bat", "tools/build_exe.bat"]


@pytest.mark.parametrize("name", BAT_FILES)
def test_batch_is_ascii_crlf(name):
    raw = (ROOT / name).read_bytes()
    # 1. только ASCII: иначе cmd.exe в русской/английской кодовой странице
    #    превращает текст в мусор и ломает разбор строк
    raw.decode("ascii")
    # 2. только CRLF: одиночных LF быть не должно
    assert raw.count(b"\n") == raw.count(b"\r\n"), "%s: найдены LF без CR" % name
    assert raw.count(b"\r\n") > 0
    # 3. первая строка отключает эхо
    assert raw.startswith(b"@echo off")


@pytest.mark.parametrize("name", BAT_FILES)
def test_batch_goto_targets_exist(name):
    text = (ROOT / name).read_text(encoding="ascii")
    labels = set(re.findall(r"^:([A-Za-z0-9_]+)", text, re.MULTILINE))
    gotos = set(re.findall(r"^\s*goto\s+([A-Za-z0-9_]+)", text, re.MULTILINE))
    missing = {target for target in gotos if target.lower() != "eof"} - labels
    assert not missing, "%s: нет меток %s" % (name, sorted(missing))


def test_start_bat_launches_web_ui():
    text = (ROOT / "start.bat").read_text(encoding="ascii")
    assert "-m rt3kit web" in text
    # путь к python ищется несколькими способами: python, py -3, .venv, python3
    assert "where python" in text
    assert "py -3" in text
    assert ".venv\\Scripts\\python.exe" in text


def test_start_admin_elevates():
    text = (ROOT / "start-admin.bat").read_text(encoding="ascii")
    assert "Start-Process" in text and "RunAs" in text


def test_no_non_ascii_in_batch_messages():
    # защита от копипаста русских сообщений внутрь .bat
    for name in BAT_FILES:
        text = (ROOT / name).read_text(encoding="ascii")
        assert not any(ord(ch) > 127 for ch in text)
