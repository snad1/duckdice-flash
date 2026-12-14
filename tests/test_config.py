import pytest

from flash.config import ConfigError, load_config

GOOD = {
    "FLASH_TG_TOKEN": "123:abc",
    "FLASH_TG_CHAT_ID": "42",
    "FLASH_FLOOR": "2.5",
    "DUCKDICE_API_KEY": "k" * 36,
    "VNC_PASSWORD": "secret",
}


def test_good_env_with_defaults():
    cfg = load_config(GOOD)
    assert cfg.tg_chat_id == 42
    assert cfg.floor == 2.5
    assert cfg.symbol == "USDT"
    assert cfg.stall_seconds == 600


@pytest.mark.parametrize("name", sorted(GOOD))
def test_each_required_value_is_refused_when_missing(name):
    env = dict(GOOD)
    env[name] = ""
    with pytest.raises(ConfigError, match=name):
        load_config(env)


@pytest.mark.parametrize("floor", ["0", "-1", "nan", "inf", "abc"])
def test_bad_floor_refused(floor):
    with pytest.raises(ConfigError, match="FLASH_FLOOR"):
        load_config({**GOOD, "FLASH_FLOOR": floor})


def test_symbol_and_stall_overrides():
    cfg = load_config({**GOOD, "FLASH_SYMBOL": "decoy", "FLASH_STALL_MINUTES": "5"})
    assert cfg.symbol == "DECOY"
    assert cfg.stall_seconds == 300


def test_bad_chat_id_and_delay_refused():
    with pytest.raises(ConfigError, match="FLASH_TG_CHAT_ID"):
        load_config({**GOOD, "FLASH_TG_CHAT_ID": "me"})
    with pytest.raises(ConfigError, match="FLASH_STALL_MINUTES"):
        load_config({**GOOD, "FLASH_STALL_MINUTES": "0"})
