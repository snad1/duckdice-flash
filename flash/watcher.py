"""Watches the DuckDice balance while Flash runs in the server browser, and reports to Telegram."""

import asyncio
import logging
import os
import sys
import time

import httpx

from .config import ConfigError, load_config
from .control import Control, serve
from .duckapi import read_balance
from .logic import State, check, status_text
from .recover import HEAL_AFTER, MAX_TRIES, Recover
from .telegram import HELP, Telegram

POLL = 30.0
SUMMARY_EVERY = 3600.0
SHOT = "/tmp/shot.png"
CONFIRM_WAIT = 15.0
GUARD_EVERY = 5.0
NO_ANSWER = ("The clicker did not answer: the page is not loaded or the script is not installed. "
             "Check /shot.")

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
    def __init__(self, cfg, http: httpx.AsyncClient, tg: Telegram, control: Control | None = None,
                 confirm_wait: float = CONFIRM_WAIT, recover: Recover | None = None):
        self.cfg = cfg
        self.http = http
        self.tg = tg
        self.control = control or Control()
        self.confirm_wait = confirm_wait
        self.recover = recover or Recover()
        self.state = State()
        self.last_summary = time.monotonic()

    def status(self) -> str:
        lines = [status_text(self.state, self.cfg.symbol, time.monotonic()),
                 self.control.clicker_line(self.recover.page if self.recover.armed else None),
                 self.recover.line(), self.control.tabs_warning()]
        return "\n".join(line for line in lines if line)

    async def start_clicker(self, first_line: str) -> bool:
        """Send the run command; once applied, arm auto-recover and confirm with a screenshot."""
        command_id = self.control.command("run")
        page = await self.control.wait_applied(command_id, self.confirm_wait)
        if page is None:
            return False
        self.recover.arm(page)
        text = f"{first_line} DuckDice button: {self.control.pages[page].button or '?'}"
        warning = self.control.tabs_warning(since=self.control.at)
        await self.tg.send(f"{text}\n{warning}" if warning else text)
        png = await screenshot()
        if png is not None:
            await self.tg.send_photo(png, "Check the bet and preset. Send /stop if anything is wrong.")
        return True

    async def drive(self, want: str) -> None:
        """Handle /run and /stop from the owner."""
        if want == "run":
            if not await self.start_clicker("Clicker started."):
                await self.tg.send(NO_ANSWER)
            return
        self.recover.disarm()
        command_id = self.control.command("stop")
        if await self.control.wait_applied(command_id, self.confirm_wait) is None:
            await self.tg.send(NO_ANSWER)
            return
        await self.tg.send("Clicker stopped. A Flash run already going finishes on its own.")

    async def guard_once(self) -> None:
        """One auto-recover step: react to the pages' reports, then to the armed page gone quiet."""
        event = self.recover.check(self.control.pages, self.control.has_pending())
        if event == "resume":
            if not await self.start_clicker("Page recovered, clicker running."):
                self.recover.disarm()
                await self.tg.send(NO_ANSWER + " Auto-recover is off.")
        elif event == "manual_reload":
            await self.tg.send("Page reloaded by hand: clicker stays stopped. Send /run to start.")
        elif event == "panel_stop":
            await self.tg.send("Clicker stopped on the page. Auto-recover is off.")
        moved_at = None if self.state.unreadable else self.state.moved_at
        event = self.recover.tick(self.control.seen_at(self.recover.page), moved_at, self.cfg.stall_seconds)
        if event == "unstick":
            await self.tg.send(f"Flash looks stuck: no balance change for {self.cfg.stall_seconds / 60:.0f} min "
                               "while the clicker runs. Restarting the browser; the clicker starts again by itself.")
            await restart_browser()
        elif event == "heal":
            await self.tg.send(f"Page not responding for {HEAL_AFTER:.0f} s (crashed or blank). "
                               "Restarting the browser; the clicker starts again by itself.")
            await restart_browser()
        elif event == "heal_again":
            await self.tg.send(f"Page still not responding. Restarting the browser again "
                               f"(try {len(self.recover.tries)} of {MAX_TRIES}).")
            await restart_browser()
        elif event == "give_up":
            await self.tg.send(f"Auto-recover gave up after {MAX_TRIES} tries in 30 min. Check /shot and noVNC.")

    async def guard(self) -> None:
        while True:
            try:
                await self.guard_once()
            except Exception:
                log.exception("Auto-recover step failed")
            await asyncio.sleep(GUARD_EVERY)

    async def handle(self, command: str) -> None:
        if command == "/status":
            await self.tg.send(self.status())
        elif command == "/shot":
            png = await screenshot()
            if png is None:
                await self.tg.send("Could not take a screenshot.")
            else:
                await self.tg.send_photo(png, self.status())
        elif command in ("/run", "/stop"):
            await self.drive("run" if command == "/run" else "stop")
        elif command == "/reset":
            self.state.baseline = self.state.balance
            await self.tg.send(f"Baseline reset.\n{self.status()}")
        elif command == "/reload":
            self.recover.disarm()
            if await restart_browser():
                await self.tg.send("Restarting the browser. Check /shot in a minute and press START if needed.")
            else:
                await self.tg.send("The browser was not running. It starts again within a few seconds.")
        elif command == "/restart":
            self.recover.disarm()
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
        control = Control()
        server = await serve(control)
        watcher = Watcher(cfg, http, tg, control)
        await tg.send("Watcher is up. Flash itself runs in the browser: check it in noVNC. " + HELP)
        await asyncio.gather(watcher.listen(), watcher.watch(), watcher.guard(), server.serve_forever())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
