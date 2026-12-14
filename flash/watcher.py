"""Watches the DuckDice balance while Flash runs in the server browser, and reports to Telegram."""

import asyncio
import logging
import os
import sys
import time

import httpx

from .config import ConfigError, load_config
from .duckapi import read_balance
from .logic import State, check, status_text
from .telegram import HELP, Telegram

POLL = 30.0
SUMMARY_EVERY = 3600.0
SHOT = "/tmp/shot.png"

log = logging.getLogger("flash.watcher")


async def screenshot() -> bytes | None:
    proc = await asyncio.create_subprocess_exec(
        "scrot", "-o", SHOT, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, err = await proc.communicate()
    if proc.returncode != 0:
        log.warning("Screenshot failed: %s", err.decode(errors="replace").strip())
        return None
    with open(SHOT, "rb") as f:
        return f.read()


async def restart_browser() -> bool:
    """Stop Chromium; the entrypoint loop starts it again. False when no Chromium was running."""
    proc = await asyncio.create_subprocess_exec("pkill", "-TERM", "-x", "chromium")
    return await proc.wait() == 0


class Watcher:
    def __init__(self, cfg, http: httpx.AsyncClient, tg: Telegram):
        self.cfg = cfg
        self.http = http
        self.tg = tg
        self.state = State()
        self.last_summary = time.monotonic()

    def status(self) -> str:
        return status_text(self.state, self.cfg.symbol, time.monotonic())

    async def handle(self, command: str) -> None:
        if command == "/status":
            await self.tg.send(self.status())
        elif command == "/shot":
            png = await screenshot()
            if png is None:
                await self.tg.send("Could not take a screenshot.")
            else:
                await self.tg.send_photo(png, self.status())
        elif command == "/reset":
            self.state.baseline = self.state.balance
            await self.tg.send(f"Baseline reset.\n{self.status()}")
        elif command == "/reload":
            if await restart_browser():
                await self.tg.send("Restarting the browser. Check /shot in a minute and press START if needed.")
            else:
                await self.tg.send("The browser was not running. It starts again within a few seconds.")
        elif command == "/restart":
            await self.tg.send("Restarting everything. The watcher says hello again in about 30 s.")
            await self.tg.ack()
            log.info("Restart requested from Telegram")
            os._exit(1)
        else:
            await self.tg.send(HELP)

    async def listen(self) -> None:
        while True:
            for command in await self.tg.commands():
                try:
                    await self.handle(command)
                except Exception:
                    log.exception("Command %s failed", command)
                    await self.tg.send("That command failed. Check the server log.")

    async def watch(self) -> None:
        while True:
            try:
                balance = await read_balance(self.http, self.cfg.api_key, self.cfg.symbol)
                for alert in check(self.state, balance, time.monotonic(),
                                   self.cfg.floor, self.cfg.stall_seconds):
                    log.info(alert)
                    await self.tg.send(alert)
                if time.monotonic() - self.last_summary >= SUMMARY_EVERY:
                    self.last_summary = time.monotonic()
                    await self.tg.send(f"Hourly update\n{self.status()}")
            except Exception:
                log.exception("Watch tick failed")
            await asyncio.sleep(POLL)


async def main() -> None:
    try:
        cfg = load_config(os.environ)
    except ConfigError as e:
        sys.exit(f"Config error: {e}")
    async with httpx.AsyncClient(timeout=15) as http:
        tg = Telegram(http, cfg.tg_token, cfg.tg_chat_id)
        watcher = Watcher(cfg, http, tg)
        await tg.send("Watcher is up. Flash itself runs in the browser: check it in noVNC. " + HELP)
        await asyncio.gather(watcher.listen(), watcher.watch())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
