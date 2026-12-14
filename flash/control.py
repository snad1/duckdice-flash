"""Bridge between Telegram commands and the Autobet Clicker userscript in the server browser.

The userscript polls GET /clicker for the latest command and reports its state with POST /clicker.
The server listens on 127.0.0.1 inside the container only. Every request must carry X-Flash-Clicker: 1,
which a web page cannot send to localhost without a CORS preflight this server never answers.
"""

import asyncio
import json
import secrets
import time

HOST = "127.0.0.1"
PORT = 8765
HEADER = "x-flash-clicker"
MAX_HEAD = 8192
MAX_BODY = 1024
COMMAND_TTL = 60.0
SEEN_FOR = 10.0
REASONS = {200: "OK", 204: "No Content", 400: "Bad Request", 403: "Forbidden", 404: "Not Found",
           405: "Method Not Allowed", 413: "Payload Too Large"}


class Control:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.id = ""
        self.want = "stop"
        self.at = 0.0
        self.running = False
        self.button = ""
        self.applied = ""
        self.page = ""
        self.reports = 0
        self.seen_at: float | None = None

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
        self.running = running
        self.button = button[:40]
        self.applied = applied[:32]
        self.page = page[:16]
        self.reports += 1
        self.seen_at = self.clock()

    def has_pending(self) -> bool:
        """A command is waiting that the clicker has not applied yet."""
        return bool(self.pending()["id"]) and self.applied != self.id

    def clicker_line(self) -> str:
        if self.seen_at is None or self.clock() - self.seen_at > SEEN_FOR:
            return "Clicker: not seen (page loading, or script not installed)"
        state = "RUNNING" if self.running else "STOPPED"
        return f"Clicker: {state}, button {self.button or '?'} (seen {self.clock() - self.seen_at:.0f} s ago)"

    async def wait_applied(self, command_id: str, timeout: float) -> bool:
        deadline = self.clock() + timeout
        while self.clock() < deadline:
            if self.applied == command_id:
                return True
            await asyncio.sleep(0.25)
        return self.applied == command_id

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
