"""Встроенные чит-коды Railroad Tycoon 3.

В игре есть консоль: нажмите «.» (точка), введите код и Enter.
RT3 Toolkit просто печатает эти коды за вас — сколько нужно раз.

Источник списка кодов: официальная справка/подсказки игры и GameFAQs
(https://gamefaqs.gamespot.com/pc/534361-railroad-tycoon-3/cheats).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

CATEGORY_MONEY = "money"
CATEGORY_TRAINS = "trains"
CATEGORY_MAP = "map"
CATEGORY_GAME = "game"

CATEGORY_LABELS = {
    CATEGORY_MONEY: "Деньги",
    CATEGORY_TRAINS: "Поезда",
    CATEGORY_MAP: "Карта и территории",
    CATEGORY_GAME: "Победа / поражение",
}


@dataclass(frozen=True)
class Cheat:
    key: str
    code: str
    title: str
    description: str
    category: str
    amount: int = 0  # прибавка в $, если код про деньги

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "code": self.code,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "category_label": CATEGORY_LABELS.get(self.category, self.category),
            "amount": self.amount,
        }


CHEATS: List[Cheat] = [
    Cheat(
        "subsidy",
        "subsidy",
        "Компании +$1 000 000",
        "Прибавка миллиона на счёт компании. Можно повторять.",
        CATEGORY_MONEY,
        1_000_000,
    ),
    Cheat(
        "bailout",
        "bailout",
        "Компании +$10 000 000",
        "Прибавка десяти миллионов на счёт компании.",
        CATEGORY_MONEY,
        10_000_000,
    ),
    Cheat(
        "fat cat",
        "fat cat",
        "Игроку +$1 000 000",
        "Деньги лично председателю (личный счёт, не компания).",
        CATEGORY_MONEY,
        1_000_000,
    ),
    Cheat(
        "big dog",
        "big dog",
        "Игроку +$10 000 000",
        "Десять миллионов на личный счёт председателя.",
        CATEGORY_MONEY,
        10_000_000,
    ),
    Cheat(
        "trains are in my blood",
        "trains are in my blood",
        "Все локомотивы доступны",
        "Открывает покупку всех типов паровозов, тепловозов и электровозов.",
        CATEGORY_TRAINS,
    ),
    Cheat(
        "go go go",
        "go go go",
        "Все поезда ×2 скорости",
        "Удваивает скорость всех поездов на карте.",
        CATEGORY_TRAINS,
    ),
    Cheat(
        "upgrade",
        "upgrade",
        "Апгрейд всех поездов до HST 125",
        "Мгновенно меняет локомотивы на самые быстрые (HST 125).",
        CATEGORY_TRAINS,
    ),
    Cheat(
        "safety first",
        "safety first",
        "Поезда не ломаются и не сталкиваются",
        "Отключает поломки и крушения.",
        CATEGORY_TRAINS,
    ),
    Cheat(
        "double shift",
        "double shift",
        "Грузы производятся ×2",
        "Все предприятия дают вдвое больше груза.",
        CATEGORY_MAP,
    ),
    Cheat(
        "passport",
        "passport",
        "Доступ ко всем территориям",
        "Снимает ограничения на строительство в чужих регионах.",
        CATEGORY_MAP,
    ),
    Cheat(
        "we have a winner",
        "we have a winner",
        "Победа в сценарии",
        "Мгновенно выигрывает текущий сценарий.",
        CATEGORY_GAME,
    ),
    Cheat(
        "we have a winner Gold",
        "we have a winner Gold",
        "Победа с золотой медалью",
        "Завершает сценарий с золотом.",
        CATEGORY_GAME,
    ),
    Cheat(
        "we have a winner Silver",
        "we have a winner Silver",
        "Победа с серебряной медалью",
        "Завершает сценарий с серебром.",
        CATEGORY_GAME,
    ),
    Cheat(
        "we have a winner Bronze",
        "we have a winner Bronze",
        "Победа с бронзовой медалью",
        "Завершает сценарий с бронзой.",
        CATEGORY_GAME,
    ),
    Cheat(
        "all is lost",
        "all is lost",
        "Проигрыш (осторожно)",
        "Мгновенно проигрывает сценарий. Только для экспериментов.",
        CATEGORY_GAME,
    ),
    Cheat(
        "oops",
        "oops",
        "Уронить все поезда (осторожно)",
        "Все поезда на карте терпят крушение.",
        CATEGORY_TRAINS,
    ),
]

_BY_KEY: Dict[str, Cheat] = {c.key.lower(): c for c in CHEATS}
_BY_CODE: Dict[str, Cheat] = {c.code.lower(): c for c in CHEATS}


def all_cheats() -> List[Cheat]:
    return list(CHEATS)


def get(key: str) -> Cheat:
    cheat = _BY_KEY.get(str(key).strip().lower()) or _BY_CODE.get(str(key).strip().lower())
    if cheat is None:
        raise KeyError(
            "неизвестный чит-код %r; доступны: %s" % (key, ", ".join(c.key for c in CHEATS))
        )
    return cheat


def find(key: str) -> Optional[Cheat]:
    try:
        return get(key)
    except KeyError:
        return None


def as_dicts() -> List[dict]:
    return [c.as_dict() for c in CHEATS]


def money_cheat_for(amount: int) -> tuple:
    """Подобрать самый экономный код для суммы и число повторов.

    Возвращает (Cheat, times). Если сумма не делится нацело — округляем вниз.
    """
    amount = abs(int(amount))
    best = None
    for cheat in CHEATS:
        if cheat.amount <= 0:
            continue
        times = amount // cheat.amount
        if times <= 0:
            continue
        leftover = amount - times * cheat.amount
        score = (times + (1 if leftover else 0), times)
        if best is None or score < best[0]:
            best = (score, cheat, times)
    if best is None:
        raise ValueError("сумма слишком мала для чит-кодов: %d" % amount)
    return best[1], max(1, best[2])
