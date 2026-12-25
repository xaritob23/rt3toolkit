import struct
import time

import pytest

from rt3kit import cheats, sim
from rt3kit.config import Config
from rt3kit.trainer import Trainer, TrainerError, parse_address


@pytest.fixture()
def trainer(tmp_path):
    config = Config(path=tmp_path / "config.json")
    trainer = Trainer(config=config)
    trainer.attach_demo()
    yield trainer
    if trainer.freezer:
        trainer.freezer.stop()


def test_demo_attach(trainer):
    status = trainer.status()
    assert status["simulated"] is True
    assert status["attached"] is True
    assert status["sim"]["company_cash"] == 4_500_000


def test_cheats_change_demo_money(trainer):
    trainer.run_cheat("bailout", times=3)
    assert trainer.sim.company_cash() == 4_500_000 + 30_000_000


def test_add_money_picks_code(trainer):
    result = trainer.add_money(20_000_000, target="company")
    assert result["granted"] == 20_000_000
    assert trainer.sim.company_cash() == 24_500_000


def test_add_money_player(trainer):
    trainer.add_money(10_000_000, target="player")
    assert trainer.sim.player_cash() == 10_250_000


def test_negative_money_rejected(trainer):
    with pytest.raises(TrainerError):
        trainer.add_money(-5)


def test_cheat_unknown_key(trainer):
    with pytest.raises(KeyError):
        trainer.run_cheat("nonsense")


def test_scan_and_write_company_cash(trainer):
    trainer.scan_first("int32", 4_500_000)
    assert sim.COMPANY_CASH_ADDR in trainer.scanner.addrs
    trainer.write_value(sim.COMPANY_CASH_ADDR, 999_999_999)
    assert trainer.sim.company_cash() == 999_999_999


def test_freeze_keeps_value(trainer):
    trainer.freeze(sim.SHARES_ADDR, 1_000_000, "int32")
    item = trainer.frozen()[0]
    assert item["value"] == 1_000_000
    assert item["address_hex"] == "0x%08X" % sim.SHARES_ADDR
    trainer.freezer.interval = 0.01
    trainer.backend.write(sim.SHARES_ADDR, struct.pack("<i", 5))
    time.sleep(0.45)
    assert trainer.sim.shares() == 1_000_000
    trainer.unfreeze(sim.SHARES_ADDR)
    assert trainer.frozen() == []


def test_scan_results_dict(trainer):
    trainer.scan_first("int32", 400_000)
    payload = trainer.scan_results(0, 10)
    assert payload["total"] >= 1
    assert payload["items"][0]["address_hex"].startswith("0x")


def test_status_contains_ui_metadata(trainer):
    status = trainer.status()
    assert {item["name"] for item in status["value_types"]}
    assert any(mode["name"] == "exact" for mode in status["scan_modes"])
    assert status["cheats"] if "cheats" in status else True


def test_parse_address():
    assert parse_address("0x10001010") == 0x10001010
    assert parse_address("1234") == 1234
    assert parse_address(77) == 77
    with pytest.raises(TrainerError):
        parse_address("zz")


def test_cheat_table_is_complete():
    keys = {cheat.key for cheat in cheats.all_cheats()}
    for expected in ("subsidy", "bailout", "fat cat", "big dog", "go go go",
                     "trains are in my blood", "upgrade", "safety first", "passport"):
        assert expected in keys
    cheat, times = cheats.money_cheat_for(25_000_000)
    assert cheat.amount * times <= 25_000_000 + cheat.amount


def test_detach(trainer):
    trainer.detach()
    assert trainer.status()["attached"] is False
    with pytest.raises(TrainerError):
        trainer.run_cheat("bailout")
