"""Balance read through DuckDice's public bot API (allowed from servers)."""

import logging

import httpx

API_BASE = "https://duckdice.io/api"

log = logging.getLogger("flash.duckapi")


async def read_balance(http: httpx.AsyncClient, api_key: str, symbol: str) -> float | None:
    """Main balance for `symbol`, or None when DuckDice can't be read (logged)."""
    try:
        r = await http.get(f"{API_BASE}/bot/stats/{symbol}", params={"api_key": api_key})
        r.raise_for_status()
        return float(r.json()["balances"]["main"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.warning("Balance read failed: %s", str(e).replace(api_key, "***"))
        return None
