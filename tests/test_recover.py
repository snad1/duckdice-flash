from flash.control import Page
from flash.recover import HEAL_AFTER, MAX_TRIES, RELOAD_GAP, RETRY_AFTER, WINDOW, Recover


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def page(clock, running=True, first_seen=None, seen_ago=0.0):
    return Page(running, "FLASH", "", first_seen if first_seen is not None else clock.now - 100, clock.now - seen_ago)


def armed():
    clock = Clock()
    recover = Recover(clock)
    recover.arm("p1")
    return clock, recover


def test_disarmed_never_acts():
    clock = Clock()
    recover = Recover(clock)
    assert recover.tick(None) is None
    assert recover.check({"p2": page(clock, running=False)}, False) is None
    assert recover.line() == "Auto-recover: off"


def test_quiet_page_heals_after_a_minute_then_resumes_on_a_new_page():
    clock, recover = armed()
    seen = clock.now
    clock.now += HEAL_AFTER - 1
    assert recover.tick(seen) is None
    clock.now += 1
    assert recover.tick(seen) == "heal"
    assert recover.tick(seen) is None
    old = {"p1": page(clock, seen_ago=HEAL_AFTER)}
    assert recover.check(old, False) is None
    clock.now += 5
    pages = {**old, "p2": page(clock, running=False, first_seen=clock.now)}
    assert recover.check(pages, False) == "resume"
    assert recover.page == "p2"
    assert recover.line() == "Auto-recover: on (since /run)"


def test_restarted_page_that_stays_silent_is_retried_then_given_up():
    clock, recover = armed()
    seen = clock.now
    clock.now += HEAL_AFTER
    events = [recover.tick(seen)]
    for _ in range(MAX_TRIES):
        clock.now += RETRY_AFTER
        events.append(recover.tick(seen))
    assert events == ["heal"] + ["heal_again"] * (MAX_TRIES - 1) + ["give_up"]
    assert not recover.armed


def test_tries_older_than_the_window_do_not_count():
    clock, recover = armed()
    for n in range(MAX_TRIES):
        seen = clock.now
        clock.now += HEAL_AFTER
        assert recover.tick(seen) == "heal"
        recover.check({f"n{n}": page(clock, first_seen=clock.now)}, False)
        clock.now += WINDOW / MAX_TRIES + 1
    seen = clock.now
    clock.now += HEAL_AFTER
    assert recover.tick(seen) == "heal"


def test_a_second_live_tab_is_ignored():
    clock, recover = armed()
    pages = {"p1": page(clock), "p2": page(clock, running=False, first_seen=clock.now)}
    assert recover.check(pages, False) is None
    assert recover.armed


def test_armed_tab_crashing_beside_a_live_tab_still_heals():
    clock, recover = armed()
    pages = {"p1": page(clock, seen_ago=HEAL_AFTER), "p2": page(clock, first_seen=clock.now - 500)}
    assert recover.check(pages, False) is None
    assert recover.tick(pages["p1"].seen_at) == "heal"


def test_reload_by_hand_replaces_the_armed_page():
    clock, recover = armed()
    last = clock.now - RELOAD_GAP - 1
    pages = {"p1": page(clock, seen_ago=RELOAD_GAP + 1), "p9": page(clock, running=False, first_seen=last + 1)}
    assert recover.check(pages, False) == "manual_reload"
    assert not recover.armed


def test_panel_stop_on_the_armed_tab_disarms():
    clock, recover = armed()
    assert recover.check({"p1": page(clock, running=False)}, True) is None
    assert recover.check({"p1": page(clock, running=False)}, False) == "panel_stop"
    assert not recover.armed


def test_disarm_stops_a_heal_in_progress():
    clock, recover = armed()
    seen = clock.now
    clock.now += HEAL_AFTER
    assert recover.tick(seen) == "heal"
    recover.disarm()
    clock.now += RETRY_AFTER
    assert recover.tick(seen) is None
    assert recover.check({"p2": page(clock, first_seen=clock.now)}, False) is None


def test_bets_stopped_on_a_live_page_unsticks_after_the_stall_time():
    clock, recover = armed()
    moved = clock.now - 3600
    clock.now += 299
    assert recover.tick(clock.now, moved, 300) is None
    clock.now += 1
    assert recover.tick(clock.now, moved, 300) == "unstick"
    assert recover.healing_since == clock.now


def test_no_unstick_while_the_balance_cannot_be_read_or_moves():
    clock, recover = armed()
    clock.now += 1000
    assert recover.tick(clock.now, None, 300) is None
    assert recover.tick(clock.now, clock.now - 10, 300) is None
    assert recover.tick(clock.now, clock.now - 1000, None) is None
