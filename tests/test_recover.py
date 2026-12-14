from flash.recover import HEAL_AFTER, MAX_TRIES, RETRY_AFTER, WINDOW, Recover


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def armed():
    clock = Clock()
    recover = Recover(clock)
    recover.arm("p1")
    return clock, recover


def test_disarmed_never_acts():
    recover = Recover(Clock())
    assert recover.tick(None) is None
    assert recover.on_report("p2", False, False) is None
    assert recover.line() == "Auto-recover: off"


def test_quiet_page_heals_after_a_minute_then_resumes_on_the_new_page():
    clock, recover = armed()
    seen = clock.now
    clock.now += HEAL_AFTER - 1
    assert recover.tick(seen) is None
    clock.now += 1
    assert recover.tick(seen) == "heal"
    assert recover.tick(seen) is None
    assert recover.on_report("p1", True, False) is None
    assert recover.on_report("p2", False, False) == "resume"
    assert recover.page == "p2"
    assert recover.on_report("p2", False, True) is None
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
    for _ in range(MAX_TRIES):
        seen = clock.now
        clock.now += HEAL_AFTER
        assert recover.tick(seen) == "heal"
        recover.on_report(f"p{clock.now}", False, False)
        clock.now += WINDOW / MAX_TRIES + 1
    seen = clock.now
    clock.now += HEAL_AFTER
    assert recover.tick(seen) == "heal"


def test_reload_by_hand_and_panel_stop_disarm():
    _, recover = armed()
    assert recover.on_report("p9", False, False) == "manual_reload"
    assert not recover.armed
    _, recover = armed()
    assert recover.on_report("p1", False, True) is None
    assert recover.on_report("p1", True, False) is None
    assert recover.on_report("p1", False, False) == "panel_stop"
    assert not recover.armed


def test_disarm_stops_a_heal_in_progress():
    clock, recover = armed()
    seen = clock.now
    clock.now += HEAL_AFTER
    assert recover.tick(seen) == "heal"
    recover.disarm()
    clock.now += RETRY_AFTER
    assert recover.tick(seen) is None
    assert recover.on_report("p2", False, False) is None
