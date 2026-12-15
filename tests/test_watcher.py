import asyncio
from types import SimpleNamespace

import pytest

from flash import watcher
from flash.control import Control
from flash.recover import HEAL_AFTER, Recover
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
        self.report({"running": want == "run", "button": "FLASHING", "applied": command_id, "page": "p1"})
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
    assert w.control.pages["p1"].running is True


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


CFG = SimpleNamespace(stall_seconds=300.0, symbol="DECOY")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Page(AppliesCommands):
    """A clicker on one page load that applies commands as they come."""

    def __init__(self, clock, page):
        super().__init__(clock)
        self.page_id = page

    def command(self, want):
        command_id = Control.command(self, want)
        self.report({"running": want == "run", "button": "FLASHING", "applied": command_id, "page": self.page_id})
        return command_id


def test_crashed_page_is_restarted_and_the_clicker_resumed(monkeypatch):
    events = []
    clock = Clock()

    async def fake_shot():
        return b"png"

    async def fake_restart():
        events.append(("pkill",))
        return True

    monkeypatch.setattr(watcher, "screenshot", fake_shot)
    monkeypatch.setattr(watcher, "restart_browser", fake_restart)
    control = Page(clock, "p1")
    w = Watcher(cfg=CFG, http=None, tg=FakeTelegram(events), control=control, recover=Recover(clock))

    async def scenario():
        await w.handle("/run")
        await w.guard_once()
        events.clear()
        clock.now += HEAL_AFTER
        await w.guard_once()
        clock.now += 5
        control.page_id = "p2"
        control.report({"running": False, "button": "FLASH", "applied": "", "page": "p2"})
        await w.guard_once()

    asyncio.run(scenario())
    assert events[0][0] == "send" and events[0][1].startswith("Page not responding for 60 s")
    assert events[1] == ("pkill",)
    assert events[2] == ("send", "Page recovered, clicker running. DuckDice button: FLASHING")
    assert events[3][0] == "photo"
    assert w.recover.armed and w.recover.page == "p2"


def test_reload_by_hand_turns_auto_recover_off(monkeypatch):
    events = []
    clock = Clock()

    async def fake_shot():
        return None

    monkeypatch.setattr(watcher, "screenshot", fake_shot)
    control = Page(clock, "p1")
    w = Watcher(cfg=CFG, http=None, tg=FakeTelegram(events), control=control, recover=Recover(clock))

    async def scenario():
        await w.handle("/run")
        clock.now += 12
        control.report({"running": False, "button": "FLASH", "applied": "", "page": "p9"})
        await w.guard_once()

    asyncio.run(scenario())
    assert events[-1] == ("send", "Page reloaded by hand: clicker stays stopped. Send /run to start.")
    assert not w.recover.armed


def test_stop_and_reload_commands_disarm(monkeypatch):
    async def fake_restart():
        return True

    monkeypatch.setattr(watcher, "restart_browser", fake_restart)
    for command in ("/stop", "/reload"):
        w = Watcher(cfg=None, http=None, tg=FakeTelegram([]), control=AppliesCommands())
        w.recover.arm("p1")
        asyncio.run(w.handle(command))
        assert not w.recover.armed


def test_second_tab_keeps_auto_recover_on_and_warns(monkeypatch):
    events = []
    clock = Clock()

    async def fake_shot():
        return None

    monkeypatch.setattr(watcher, "screenshot", fake_shot)
    control = Page(clock, "p1")
    control.report({"running": False, "button": "FLASH", "applied": "", "page": "p2"})
    w = Watcher(cfg=CFG, http=None, tg=FakeTelegram(events), control=control, recover=Recover(clock))

    async def scenario():
        await w.handle("/run")
        control.report({"running": False, "button": "FLASH", "applied": "", "page": "p2"})
        await w.guard_once()

    asyncio.run(scenario())
    assert events[0] == ("send", "Clicker started. DuckDice button: FLASHING\n"
                                 "2 DuckDice tabs are open: close the extra ones so only one runs Flash.")
    assert w.recover.armed and w.recover.page == "p1"


def test_stuck_flash_on_a_live_page_restarts_and_resumes(monkeypatch):
    events = []
    clock = Clock()

    async def fake_shot():
        return None

    async def fake_restart():
        events.append(("pkill",))
        return True

    monkeypatch.setattr(watcher, "screenshot", fake_shot)
    monkeypatch.setattr(watcher, "restart_browser", fake_restart)
    control = Page(clock, "p1")
    w = Watcher(cfg=CFG, http=None, tg=FakeTelegram(events), control=control, recover=Recover(clock))
    w.state.balance, w.state.moved_at = 100.0, clock.now

    async def scenario():
        await w.handle("/run")
        events.clear()
        for _ in range(int(CFG.stall_seconds // 30)):
            clock.now += 30
            control.report({"running": True, "button": "FLASHING", "applied": control.pages["p1"].applied,
                            "page": "p1"})
            await w.guard_once()
        clock.now += 5
        control.page_id = "p2"
        control.report({"running": False, "button": "FLASH", "applied": "", "page": "p2"})
        await w.guard_once()

    asyncio.run(scenario())
    assert events[0] == ("send", "Flash looks stuck: no balance change for 5 min while the clicker runs. "
                                 "Restarting the browser; the clicker starts again by itself.")
    assert events[1] == ("pkill",)
    assert events[2] == ("send", "Page recovered, clicker running. DuckDice button: FLASHING")
    assert w.recover.armed and w.recover.page == "p2"
