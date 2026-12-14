import asyncio
import json

from flash.control import COMMAND_TTL, Control, serve


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


async def request(port, raw: bytes):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    await writer.drain()
    data = await reader.read()
    writer.close()
    head, _, body = data.partition(b"\r\n\r\n")
    return int(head.split()[1]), body


def http(method, path="/clicker", body=b"", header=True):
    lines = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1"]
    if header:
        lines.append("X-Flash-Clicker: 1")
    lines.append(f"Content-Length: {len(body)}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


def with_server(control, *raws):
    async def go():
        server = await serve(control, port=0)
        port = server.sockets[0].getsockname()[1]
        try:
            return [await request(port, raw) for raw in raws]
        finally:
            server.close()
            await server.wait_closed()
    return asyncio.run(go())


def test_requests_without_the_header_or_off_path_are_refused():
    control = Control()
    results = with_server(control, http("GET", header=False), http("GET", "/other"), http("DELETE"),
                          http("POST", body=b"x" * 2000))
    assert [status for status, _ in results] == [403, 404, 405, 413]
    assert control.pages == {}


def test_get_returns_the_latest_command_until_it_expires():
    clock = Clock()
    control = Control(clock)
    assert control.pending() == {"id": "", "want": "stop", "age": 0}
    command_id = control.command("run")
    clock.now += 5
    [(status, body)] = with_server(control, http("GET"))
    assert status == 200
    assert json.loads(body) == {"id": command_id, "want": "run", "age": 5.0}
    clock.now += COMMAND_TTL
    assert control.pending()["id"] == ""


def test_post_report_updates_the_clicker_state():
    clock = Clock()
    control = Control(clock)
    report = json.dumps({"running": True, "button": "FLASHING", "applied": "abc", "page": "x" * 30}).encode()
    [(status, _)] = with_server(control, http("POST", body=report))
    assert status == 204
    state = control.pages["x" * 16]
    assert (state.running, state.button, state.applied) == (True, "FLASHING", "abc")
    assert control.applied_by("abc") == "x" * 16
    clock.now += 2
    assert control.clicker_line() == "Clicker: RUNNING, button FLASHING (seen 2 s ago)"


def test_bad_reports_are_rejected_without_changing_state():
    control = Control()
    results = with_server(control, http("POST", body=b"not json"),
                          http("POST", body=json.dumps({"running": "yes"}).encode()),
                          http("POST", body=b"[1, 2]"))
    assert [status for status, _ in results] == [400, 400, 400]
    assert control.pages == {}


def test_clicker_not_seen_when_reports_stop():
    clock = Clock()
    control = Control(clock)
    assert control.clicker_line() == "Clicker: not seen (page loading, or script not installed)"
    control.report({"running": False, "button": "FLASH", "applied": ""})
    clock.now += 11
    assert control.live_pages() == 0
    assert control.clicker_line() == "Clicker: not seen (page loading, or script not installed)"


def test_two_live_tabs_give_a_warning_and_lines_follow_the_asked_page():
    clock = Clock()
    control = Control(clock)
    control.report({"running": True, "button": "FLASHING", "applied": "a", "page": "p1"})
    clock.now += 1
    control.report({"running": False, "button": "FLASH", "applied": "a", "page": "p2"})
    assert control.live_pages() == 2
    assert control.tabs_warning() == "2 DuckDice tabs are open: close the extra ones so only one runs Flash."
    assert control.clicker_line("p1").startswith("Clicker: RUNNING")
    assert control.clicker_line().startswith("Clicker: STOPPED")
