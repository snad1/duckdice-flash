"""Balance watch rules: pure, no browser or network."""

from dataclasses import dataclass


@dataclass
class State:
    baseline: float | None = None
    balance: float | None = None
    moved_at: float | None = None
    below_floor: bool = False
    stalled: bool = False
    unreadable: bool = False

    @property
    def change(self) -> float | None:
        if self.baseline is None or self.balance is None:
            return None
        return self.balance - self.baseline


def check(state: State, balance: float | None, now: float,
          floor: float, stall_seconds: float) -> list[str]:
    """Record one balance read and return the alerts it raises (each fires once until cleared)."""
    if balance is None:
        if state.unreadable:
            return []
        state.unreadable = True
        return ["Could not read the balance from DuckDice. Retrying every 30 s."]

    alerts = []
    if state.unreadable:
        state.unreadable = False
        alerts.append(f"Balance readable again: {balance:.8f}")
    if state.baseline is None:
        state.baseline = balance
    if state.balance is None or balance != state.balance:
        state.moved_at = now
        if state.stalled:
            state.stalled = False
            alerts.append("Bets are moving again.")
    state.balance = balance

    if balance < floor and not state.below_floor:
        state.below_floor = True
        alerts.append(f"Balance {balance:.8f} is below floor {floor:.8f}: stop Flash in noVNC")
    elif balance >= floor and state.below_floor:
        state.below_floor = False
        alerts.append(f"Balance {balance:.8f} is back above floor {floor:.8f}")

    if not state.stalled and now - state.moved_at >= stall_seconds:
        state.stalled = True
        alerts.append(f"No bets for {stall_seconds / 60:.0f} minutes: send /shot to look, /reload to restart the browser")
    return alerts


def status_text(state: State, symbol: str, now: float) -> str:
    if state.balance is None:
        return "Balance not read yet."
    change = "n/a" if state.change is None else f"{state.change:+.8f}"
    idle = 0 if state.moved_at is None else int((now - state.moved_at) // 60)
    return (f"Balance: {state.balance:.8f} {symbol}\n"
            f"Change since /reset: {change} {symbol}\n"
            f"Last balance move: {idle} min ago")
