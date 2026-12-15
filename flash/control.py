"""Bridge between Telegram commands and the Autobet Clicker userscript in the server browser.

The userscript polls GET /clicker for the latest command and reports its state with POST /clicker.
The server listens on 127.0.0.1 inside the container only. Every request must carry X-Flash-Clicker: 1,
which a web page cannot send to localhost without a CORS preflight this server never answers.
"""

import asyncio
import json
import secrets
import time
from dataclasses import dataclass

HOST = "127.0.0.1"
PORT = 8765
HEADER = "x-flash-clicker"
MAX_HEAD = 8192
MAX_BODY = 1024
COMMAND_TTL = 60.0
SEEN_FOR = 10.0
FORGET_AFTER = 600.0
TABS_WARNING = "{n} DuckDice tabs are open: close the extra ones so only one runs Flash."
REASONS = {200: "OK", 204: "No Content", 400: "Bad Request", 403: "Forbidden", 404: "Not Found",
           405: "Method Not Allowed", 413: "Payload Too Large"}


@dataclass
class Page:
    """Latest report from one page load of the clicker."""
    running: bool
    button: str
    applied: str
    first_seen: float
    seen_at: float


class Control:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.id = ""
        self.want = "stop"
        self.at = 0.0
        self.pages: dict[str, Page] = {}

    def command(self, want: str) -> str:
        self.id = secrets.token_hex(8)
        self.want = want
        self.at = self.clock()
        return self.id

    def pending(self) -> dict:
        age = self.clock() - self.at
        if not self.id or age > COMMAND_TTL:
            return {"id": "", "want": self.want, "age": 0}
        return {"id": self.id, "want": self.want, "age": round(age, 1)}

    def report(self, data: dict) -> None:
        running, button = data.get("running"), data.get("button", "")
        applied, page = data.get("applied", ""), data.get("page", "")
        if not isinstance(running, bool) or not all(isinstance(v, str) for v in (button, applied, page)):
            raise ValueError("bad report")
        now = self.clock()
        self.pages = {k: p for k, p in self.pages.items() if now - p.seen_at <= FORGET_AFTER}
        page = page[:16]
        first_seen = self.pages[page].first_seen if page in self.pages else now
        self.pages[page] = Page(running, button[:40], applied[:32], first_seen, now)

    def applied_by(self, command_id: str) -> str | None:
        """The page that applied the command, or None."""
        return next((key for key, p in self.pages.items() if p.applied == command_id), None)

    def has_pending(self) -> bool:
        """A command is waiting that no page has applied yet."""
        return bool(self.pending()["id"]) and self.applied_by(self.id) is None

    def seen_at(self, page: str) -> float | None:
        return self.pages[page].seen_at if page in self.pages else None

    def live_pages(self, since: float = 0.0) -> int:
        """Pages seen in the last few seconds, and not before `since`."""
        return sum(1 for p in self.pages.values() if self.clock() - p.seen_at <= SEEN_FOR and p.seen_at >= since)

    def tabs_warning(self, since: float = 0.0) -> str | None:
        n = self.live_pages(since)
        return TABS_WARNING.format(n=n) if n > 1 else None

    def clicker_line(self, page: str | None = None) -> str:
        """State of the given page, else of the page seen most recently."""
        state = self.pages.get(page) if page in self.pages else max(
            self.pages.values(), key=lambda p: p.seen_at, default=None)
        if state is None or self.clock() - state.seen_at > SEEN_FOR:
            return "Clicker: not seen (page loading, or script not installed)"
        word = "RUNNING" if state.running else "STOPPED"
        return f"Clicker: {word}, button {state.button or '?'} (seen {self.clock() - state.seen_at:.0f} s ago)"

    async def wait_applied(self, command_id: str, timeout: float) -> str | None:
        """Wait until a page applies the command; return that page, or None on timeout."""
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            page = self.applied_by(command_id)
            if page is not None:
                return page
            await asyncio.sleep(0.25)
        return self.applied_by(command_id)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            status, body = await self._respond(reader)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ValueError):
            status, body = 400, None
        payload = json.dumps(body).encode() if body is not None else b""
        head = (f"HTTP/1.1 {status} {REASONS[status]}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n")
        try:
            writer.write(head.encode() + payload)
            await writer.drain()
        finally:
            writer.close()

    async def _respond(self, reader: asyncio.StreamReader) -> tuple[int, dict | None]:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        lines = head.decode("latin-1").split("\r\n")
        method, path, _ = lines[0].split(" ", 2)
        headers = {k.strip().lower(): v.strip() for k, v in (line.split(":", 1) for line in lines[1:] if ":" in line)}
        if path != "/clicker":
            return 404, None
        if method not in ("GET", "POST"):
            return 405, None
        if headers.get(HEADER) != "1":
            return 403, None
        if method == "GET":
            return 200, self.pending()
        length = int(headers.get("content-length", "0"))
        if length > MAX_BODY:
            return 413, None
        raw = await asyncio.wait_for(reader.readexactly(length), 5) if length else b"{}"
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("bad report")
        self.report(data)
        return 204, None


async def serve(control: Control, host: str = HOST, port: int = PORT) -> asyncio.base_events.Server:
    return await asyncio.start_server(control.handle, host, port, limit=MAX_HEAD)
