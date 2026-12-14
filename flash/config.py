"""Runner settings from the environment, checked before anything starts."""

import math
from dataclasses import dataclass
from typing import Mapping


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    tg_token: str
    tg_chat_id: int
    floor: float
    api_key: str
    symbol: str
    stall_seconds: float


def _required(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def _number(env: Mapping[str, str], name: str, default: str | None = None,
            minimum: float = 0.0, maximum: float = math.inf) -> float:
    raw = (env.get(name) or "").strip() or default
    if raw is None:
        raise ConfigError(f"{name} is required")
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number") from None
    if not math.isfinite(value) or value < minimum or value > maximum:
        raise ConfigError(f"{name} must be between {minimum:g} and {maximum:g}")
    return value


def load_config(env: Mapping[str, str]) -> Config:
    """Build the config, or raise ConfigError naming the first bad variable."""
    chat = _required(env, "FLASH_TG_CHAT_ID")
    try:
        chat_id = int(chat)
    except ValueError:
        raise ConfigError("FLASH_TG_CHAT_ID must be a whole number") from None
    _required(env, "VNC_PASSWORD")
    floor = _number(env, "FLASH_FLOOR")
    if floor <= 0:
        raise ConfigError("FLASH_FLOOR must be above 0")
    return Config(
        tg_token=_required(env, "FLASH_TG_TOKEN"),
        tg_chat_id=chat_id,
        floor=floor,
        api_key=_required(env, "DUCKDICE_API_KEY"),
        symbol=((env.get("FLASH_SYMBOL") or "").strip() or "USDT").upper(),
        stall_seconds=60 * _number(env, "FLASH_STALL_MINUTES", "10", minimum=1, maximum=1440),
    )
