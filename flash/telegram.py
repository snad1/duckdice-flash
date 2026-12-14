"""Telegram bot for the watcher: owner-only commands, fixed reply texts."""

import asyncio
import logging

import httpx

COMMANDS = ("/status", "/shot", "/run", "/stop", "/reset", "/reload", "/restart")
HELP = "Commands: /status /shot /run /stop /reset /reload /restart"

log = logging.getLogger("flash.telegram")


class Telegram:
    def __init__(self, http: httpx.AsyncClient, token: str, chat_id: int, retry_delay: float = 10.0):
        self._http = http
        self._base = f"https://api.telegram.org/bot{token}"
        self._token = token
        self.chat_id = chat_id
        self._offset = 0
        self._retry_delay = retry_delay

    def _safe(self, error: Exception) -> str:
        return str(error).replace(self._token, "***")

    async def send(self, text: str) -> None:
        try:
            r = await self._http.post(f"{self._base}/sendMessage",
                                      json={"chat_id": self.chat_id, "text": text})
            r.raise_for_status()
        except httpx.HTTPError as e:
            log.warning("Telegram send failed: %s", self._safe(e))

    async def send_photo(self, png: bytes, caption: str = "") -> None:
        try:
            r = await self._http.post(f"{self._base}/sendPhoto",
                                      data={"chat_id": str(self.chat_id), "caption": caption},
                                      files={"photo": ("page.png", png, "image/png")})
            r.raise_for_status()
        except httpx.HTTPError as e:
            log.warning("Telegram photo failed: %s", self._safe(e))

    async def ack(self) -> None:
        """Confirm every update read so far, so a restart does not get the same command again."""
        try:
            r = await self._http.get(f"{self._base}/getUpdates",
                                     params={"offset": self._offset, "timeout": 0})
            r.raise_for_status()
        except httpx.HTTPError as e:
            log.warning("Telegram ack failed: %s", self._safe(e))

    async def commands(self, timeout: int = 25) -> list[str]:
        """Next batch of commands from the owner's chat; other chats are dropped and logged."""
        try:
            r = await self._http.get(f"{self._base}/getUpdates",
                                     params={"offset": self._offset, "timeout": timeout},
                                     timeout=timeout + 10)
            r.raise_for_status()
            updates = r.json().get("result", [])
        except (httpx.HTTPError, ValueError) as e:
            log.warning("Telegram poll failed: %s", self._safe(e))
            await asyncio.sleep(self._retry_delay)
            return []
        found = []
        for update in updates:
            self._offset = max(self._offset, int(update.get("update_id", 0)) + 1)
            message = update.get("message") or {}
            chat = (message.get("chat") or {}).get("id")
            words = (message.get("text") or "").split()
            if chat != self.chat_id:
                log.warning("Ignored a message from chat %s", chat)
                continue
            word = words[0].split("@", 1)[0].lower() if words else ""
            found.append(word if word in COMMANDS else "/help")
        return found
