import shutil

import pytest

from rt3kit import saves
from rt3kit.config import Config
from rt3kit.trainer import Trainer

from .synth import build_map, build_save

COMPANIES = [("Great Republic", 1_100_000.0), ("Edinburgh Express", 42_000.5)]


@pytest.fixture()
def save_file(tmp_path):
    saves_root = tmp_path / "saves"
    saves_root.mkdir()
    path = saves_root / "British Isles 1.gms"
    path.write_bytes(build_save(COMPANIES))
    return path


def test_inspect_file(save_file):
    info = saves.inspect_file(save_file)
    assert info["version"] == 9701
    assert info["source_map"] == "British Isles.gmp"
    assert info["collections"] == 1
    assert {c["name"] for c in info["companies"]} == {c[0] for c in COMPANIES}
    assert info["supported"] is True
    assert len(info["sha256"]) == 64


def test_set_company_cash_writes_backup_and_verifies(save_file):
    result = saves.set_company_cash(save_file, "Great Republic", 50_000_000)
    assert result["old_cash"] == 1_100_000.0
    assert result["verified_cash"] == 50_000_000.0
    assert result["backup"] is not None
    backup = saves.Path(result["backup"])
    assert backup.is_file()
    # в резервной копии — старые деньги
    old = saves.inspect_file(backup)
    assert {c["name"]: c["cash"] for c in old["companies"]}["Great Republic"] == 1_100_000.0
    # в самом файле — новые
    new = saves.inspect_file(save_file)
    assert {c["name"]: c["cash"] for c in new["companies"]}["Great Republic"] == 50_000_000.0


def test_dry_run_does_not_touch_file(save_file):
    before = save_file.read_bytes()
    result = saves.set_company_cash(save_file, "Edinburgh Express", 123.0, dry_run=True)
    assert result["dry_run"] is True
    assert save_file.read_bytes() == before


def test_unknown_company(save_file):
    with pytest.raises(ValueError) as exc:
        saves.set_company_cash(save_file, "No Such Co", 1.0)
    assert "не найдена" in str(exc.value)


def test_map_without_companies(tmp_path):
    path = tmp_path / "Go West!.gmp"
    path.write_bytes(build_map())
    with pytest.raises(saves.savefmt.SaveFormatError):
        saves.set_company_cash(path, "Great Republic", 1.0)


def test_list_saves(tmp_path, save_file):
    items = saves.list_saves(save_file.parent)
    assert [item["name"] for item in items] == [save_file.name]


def test_trainer_saves_flow(tmp_path, save_file):
    config = Config(path=tmp_path / "config.json")
    trainer = Trainer(config=config)
    trainer.set_saves_dir(str(save_file.parent))
    listing = trainer.list_saves()
    assert listing["items"]
    info = trainer.inspect_save(save_file.name)
    assert info["name"] == save_file.name
    result = trainer.set_company_cash(save_file.name, "Great Republic", 5_000_000)
    assert result["verified_cash"] == 5_000_000.0
    backup = trainer.backup_save(save_file.name)
    assert saves.Path(backup["backup"]).is_file()
