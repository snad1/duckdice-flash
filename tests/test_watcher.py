import asyncio

import pytest

from flash import watcher
from flash.control import Control
from flash.watcher import NO_ANSWER, Watcher


class FakeTelegram:
    def __init__(self, events):
        self.events = events

    async def send(self, text):
        self.events.append(("send", text))

    async def ack(self):
        self.events.append(("ack",))

    async def send_photo(self, png, caption=""):
        self.events.append(("photo", caption))


class Exited(Exception):
    pass


def make(events):
    return Watcher(cfg=None, http=None, tg=FakeTelegram(events))


@pytest.mark.parametrize("running, reply", [
    (True, "Restarting the browser. Check /shot in a minute and press START if needed."),
    (False, "The browser was not running. It starts again within a few seconds."),
])
def test_reload_restarts_the_browser(monkeypatch, running, reply):
    events = []

    async def fake_restart():
        events.append(("pkill",))
        return running

    monkeypatch.setattr(watcher, "restart_browser", fake_restart)
    asyncio.run(make(events).handle("/reload"))
    assert events == [("pkill",), ("send", reply)]


def test_restart_replies_then_acks_then_exits(monkeypatch):
    events = []

    def fake_exit(code):
        events.append(("exit", code))
        raise Exited

    monkeypatch.setattr(watcher.os, "_exit", fake_exit)
    with pytest.raises(Exited):
        asyncio.run(make(events).handle("/restart"))
    assert events == [
        ("send", "Restarting everything. The watcher says hello again in about 30 s."),
        ("ack",),
        ("exit", 1),
    ]


class AppliesCommands(Control):
    """Acts like the userscript: applies every command at once and reports the button text."""

    def command(self, want):
        command_id = super().command(want)
        self.report({"running": want == "run", "button": "FLASHING", "applied": command_id})
        return command_id


def test_run_confirms_and_sends_a_screenshot(monkeypatch):
    events = []

    async def fake_shot():
        return b"png"

    monkeypatch.setattr(watcher, "screenshot", fake_shot)
    w = Watcher(cfg=None, http=None, tg=FakeTelegram(events), control=AppliesCommands())
    asyncio.run(w.handle("/run"))
    assert events == [
        ("send", "Clicker started. DuckDice button: FLASHING"),
        ("photo", "Check the bet and preset. Send /stop if anything is wrong."),
    ]
    assert w.control.running is True


def test_stop_confirms():
    events = []
    w = Watcher(cfg=None, http=None, tg=FakeTelegram(events), control=AppliesCommands())
    asyncio.run(w.handle("/stop"))
    assert events == [("send", "Clicker stopped. A Flash run already going finishes on its own.")]


def test_run_without_a_clicker_says_so():
    events = []
    w = Watcher(cfg=None, http=None, tg=FakeTelegram(events), confirm_wait=0.3)
    asyncio.run(w.handle("/run"))
    assert events == [("send", NO_ANSWER)]
