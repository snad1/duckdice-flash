from flash.logic import State, check, status_text

FLOOR = 2.5
STALL = 600.0


def test_first_read_sets_baseline_without_alerts():
    s = State()
    assert check(s, 10.0, 0, FLOOR, STALL) == []
    assert s.baseline == 10.0 and s.change == 0


def test_floor_alerts_once_and_rearms_on_recovery():
    s = State()
    check(s, 10.0, 0, FLOOR, STALL)
    assert check(s, 2.0, 30, FLOOR, STALL) == [
        "Balance 2.00000000 is below floor 2.50000000: stop Flash in noVNC"]
    assert check(s, 1.9, 60, FLOOR, STALL) == []
    assert check(s, 3.0, 90, FLOOR, STALL) == ["Balance 3.00000000 is back above floor 2.50000000"]
    assert len(check(s, 2.0, 120, FLOOR, STALL)) == 1


def test_stall_alerts_once_and_clears_when_balance_moves():
    s = State()
    check(s, 10.0, 0, FLOOR, STALL)
    assert check(s, 10.0, STALL - 1, FLOOR, STALL) == []
    assert check(s, 10.0, STALL, FLOOR, STALL) == ["No bets for 10 minutes: send /shot to look, /reload to restart the browser"]
    assert check(s, 10.0, STALL + 30, FLOOR, STALL) == []
    assert check(s, 10.1, STALL + 60, FLOOR, STALL) == ["Bets are moving again."]


def test_unreadable_balance_alerts_once_then_recovers():
    s = State()
    check(s, 10.0, 0, FLOOR, STALL)
    assert len(check(s, None, 30, FLOOR, STALL)) == 1
    assert check(s, None, 60, FLOOR, STALL) == []
    assert check(s, 10.0, 90, FLOOR, STALL) == ["Balance readable again: 10.00000000"]


def test_status_text():
    s = State()
    assert status_text(s, "USDT", 0) == "Balance not read yet."
    check(s, 10.0, 0, FLOOR, STALL)
    check(s, 10.5, 60, FLOOR, STALL)
    text = status_text(s, "USDT", 180)
    assert "Balance: 10.50000000 USDT" in text
    assert "Change since /reset: +0.50000000 USDT" in text
    assert "Last balance move: 2 min ago" in text
