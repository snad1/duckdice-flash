import asyncio

import pytest

from flash import watcher
from flash.watcher import Watcher


class FakeTelegram:
    def __init__(self, events):
        self.events = events

    async def send(self, text):
        self.events.append(("send", text))

    async def ack(self):
        self.events.append(("ack",))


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
