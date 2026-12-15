"""Decides when to restart a dead DuckDice page while the owner has the clicker running.

Armed by a confirmed /run, disarmed by anything the owner does by hand. A page that stops reporting is
restarted, and so is a live page whose bets have stopped (no balance change for the stall time, as when
Flash hangs on FLASHING); a page that first reports after that restart gets the run command again. Only the armed
page counts: other open tabs are ignored. The armed page going quiet while a page that appeared after
its last report is alive is a reload by hand, which stays manual.
"""

import time

HEAL_AFTER = 60.0
RETRY_AFTER = 120.0
MAX_TRIES = 3
RELOAD_GAP = 10.0
WINDOW = 1800.0


class Recover:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.armed = False
        self.page = ""
        self.armed_at = 0.0
        self.healing_since: float | None = None
        self.tries: list[float] = []

    def arm(self, page: str) -> None:
        self.armed = True
        self.page = page
        self.armed_at = self.clock()
        self.healing_since = None

    def disarm(self) -> None:
        self.armed = False
        self.healing_since = None

    def check(self, pages: dict, pending: bool) -> str | None:
        """Classify the pages' reports: "resume", "manual_reload", "panel_stop" or None."""
        if not self.armed:
            return None
        now = self.clock()
        if self.healing_since is not None:
            fresh = next((key for key, p in pages.items() if p.first_seen >= self.healing_since), None)
            if fresh is None:
                return None
            self.page = fresh
            self.healing_since = None
            return "resume"
        armed = pages.get(self.page)
        if armed is None:
            return None
        if now - armed.seen_at <= RELOAD_GAP:
            if not armed.running and not pending:
                self.disarm()
                return "panel_stop"
            return None
        replaced = any(key != self.page and p.first_seen >= armed.seen_at - 2 and now - p.seen_at <= RELOAD_GAP
                       for key, p in pages.items())
        if replaced:
            self.disarm()
            return "manual_reload"
        return None

    def tick(self, seen_at: float | None, moved_at: float | None = None,
             stall_seconds: float | None = None) -> str | None:
        """Return "heal" (page quiet), "unstick" (bets stopped), "heal_again" or "give_up", else None.

        moved_at is the last balance change, or None while the balance can't be read; the stall time
        counts from the later of that change and the moment the clicker was armed.
        """
        if not self.armed:
            return None
        now = self.clock()
        if self.healing_since is None:
            if seen_at is None or now - seen_at >= HEAL_AFTER:
                event = "heal"
            elif stall_seconds and moved_at is not None and now - max(moved_at, self.armed_at) >= stall_seconds:
                event = "unstick"
            else:
                return None
        elif now - self.healing_since >= RETRY_AFTER:
            event = "heal_again"
        else:
            return None
        self.tries = [t for t in self.tries if now - t < WINDOW]
        if len(self.tries) >= MAX_TRIES:
            self.disarm()
            return "give_up"
        self.tries.append(now)
        self.healing_since = now
        return event

    def line(self) -> str:
        return "Auto-recover: on (since /run)" if self.armed else "Auto-recover: off"
