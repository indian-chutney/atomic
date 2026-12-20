from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class TimerSession:
    total_minutes: int
    subject: str | None = None
    elapsed_seconds: float = 0.0
    running: bool = False
    started: bool = False
    _last_tick: float = field(default=0.0, init=False, repr=False)
    _expected_completion_at: datetime | None = field(default=None, init=False, repr=False)
    _pause_started_at: datetime | None = field(default=None, init=False, repr=False)

    def set_duration(self, minutes: int) -> None:
        self.total_minutes = max(int(minutes), 0)
        self.elapsed_seconds = 0.0
        self.running = False
        self.started = False
        self._last_tick = 0.0

    @property
    def total_seconds(self) -> int:
        return self.total_minutes * 60

    def start(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        self.started = True
        self.running = True
        self._last_tick = time.monotonic() if now is None else now
        current_time = datetime.now() if wall_now is None else wall_now
        self._expected_completion_at = current_time + timedelta(seconds=self.total_seconds)
        self._pause_started_at = None

    def tick(self, now: float | None = None) -> None:
        if not self.running:
            return
        current = time.monotonic() if now is None else now
        delta = max(current - self._last_tick, 0.0)
        self.elapsed_seconds = min(self.total_seconds, self.elapsed_seconds + delta)
        self._last_tick = current
        if self.elapsed_seconds >= self.total_seconds:
            self.running = False

    def pause(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        self.tick(now=now)
        self.running = False
        if self.started and not self.finished:
            self._pause_started_at = datetime.now() if wall_now is None else wall_now

    def resume(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        if self.finished:
            return
        current_time = datetime.now() if wall_now is None else wall_now
        if self._pause_started_at is not None and self._expected_completion_at is not None:
            self._expected_completion_at += current_time - self._pause_started_at
            self._pause_started_at = None
        self.running = True
        self._last_tick = time.monotonic() if now is None else now

    def expected_completion_at(self, now: datetime | None = None) -> datetime | None:
        if self._expected_completion_at is None:
            return None
        if self._pause_started_at is None:
            return self._expected_completion_at
        current_time = datetime.now() if now is None else now
        return self._expected_completion_at + (current_time - self._pause_started_at)

    @property
    def finished(self) -> bool:
        return self.total_seconds > 0 and self.elapsed_seconds >= self.total_seconds

    @property
    def remaining_seconds(self) -> int:
        return max(self.total_seconds - math.floor(self.elapsed_seconds), 0)

    @property
    def time_until_completion_seconds(self) -> int:
        if not self.started or self.finished:
            return 0
        return self.remaining_seconds

    @property
    def productive_minutes(self) -> int:
        return max(math.floor(self.elapsed_seconds / 60), 0)

    @property
    def has_unsaved_work(self) -> bool:
        return self.started and not self.finished and (self.running or self.elapsed_seconds > 0)


@dataclass
class CycleSession:
    focus_minutes: int
    break_minutes: int
    cycles: int
    subject: str | None = None
    current_cycle: int = field(default=1, init=False)
    phase: str = field(default="focus", init=False)
    _timer: TimerSession = field(init=False, repr=False)
    _started: bool = field(default=False, init=False, repr=False)
    _finished: bool = field(default=False, init=False, repr=False)
    _expected_completion_at: datetime | None = field(default=None, init=False, repr=False)
    _pause_started_at: datetime | None = field(default=None, init=False, repr=False)
    _phase_started_at: float = field(default=0.0, init=False, repr=False)
    _regain_deadline: float | None = field(default=None, init=False, repr=False)
    _regain_used: bool = field(default=False, init=False, repr=False)
    _held_focus_timer: TimerSession | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self.focus_minutes = int(self.focus_minutes)
        self.break_minutes = int(self.break_minutes)
        self.cycles = int(self.cycles)
        if self.focus_minutes <= 0 or self.break_minutes < 0 or self.cycles <= 0:
            raise ValueError("Focus duration and cycles must be positive; break duration cannot be negative.")
        self._timer = TimerSession(self.focus_minutes, self.subject)

    def start(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        self._started = True
        current = time.monotonic() if now is None else now
        self._timer.start(now=current)
        self._phase_started_at = current
        current_time = datetime.now() if wall_now is None else wall_now
        total_seconds = (
            self.cycles * self.focus_minutes + (self.cycles - 1) * self.break_minutes
        ) * 60
        self._expected_completion_at = current_time + timedelta(seconds=total_seconds)
        self._pause_started_at = None

    def tick(self, now: float | None = None) -> int | None:
        if self._finished:
            return None

        current = time.monotonic() if now is None else now
        self._timer.tick(now=current)
        if not self._timer.finished:
            return None

        if self.phase == "break":
            if self._held_focus_timer is not None:
                self.phase = "focus"
                self._timer = self._held_focus_timer
                self._held_focus_timer = None
                self._timer.resume(now=current)
                self._phase_started_at = current
            else:
                self.current_cycle += 1
                self.phase = "focus"
                self._start_phase(current)
            return None

        productive_minutes = self._timer.productive_minutes
        if self.current_cycle >= self.cycles:
            self._finished = True
        elif self.break_minutes:
            self.phase = "break"
            self._start_phase(current)
        else:
            self.current_cycle += 1
            self._start_phase(current)
        return productive_minutes

    def _start_phase(self, now: float | None) -> None:
        current = time.monotonic() if now is None else now
        minutes = self.break_minutes if self.phase == "break" else self.focus_minutes
        self._timer = TimerSession(minutes, self.subject)
        self._timer.start(now=current)
        self._phase_started_at = current

    def can_skip_break_and_regain(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return (
            self._started
            and not self._finished
            and self.phase == "break"
            and self.break_minutes > 0
            and not self._regain_used
            and 0 <= current - self._phase_started_at < 10
        )

    def skip_break_and_regain(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        self._timer.tick(now=current)
        if not self.can_skip_break_and_regain(now=current):
            return False

        self._apply_pause_to_completion_estimate()
        if self._expected_completion_at is not None:
            self._expected_completion_at -= timedelta(seconds=self._timer.remaining_seconds)

        self._regain_used = True
        self.current_cycle += 1
        self.phase = "focus"
        self._timer = TimerSession(self.focus_minutes, self.subject)
        self._timer.start(now=current)
        self._phase_started_at = current
        self._regain_deadline = current + self.focus_minutes * 30
        return True

    def can_regain_break(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return (
            self._started
            and not self._finished
            and self.phase == "focus"
            and self._regain_used
            and self._held_focus_timer is None
            and self._regain_deadline is not None
            and current < self._regain_deadline
            and self.break_minutes > 0
        )

    def regain_break(self, now: float | None = None, wall_now: datetime | None = None) -> bool:
        current = time.monotonic() if now is None else now
        self._timer.tick(now=current)
        if not self.can_regain_break(now=current) or self._timer.finished:
            return False

        self._apply_pause_to_completion_estimate(wall_now=wall_now)
        self._timer.pause(now=current, wall_now=wall_now)
        self._held_focus_timer = self._timer
        self.phase = "break"
        self._timer = TimerSession(self.break_minutes, self.subject)
        self._timer.start(now=current, wall_now=wall_now)
        self._phase_started_at = current
        self._regain_deadline = None
        if self._expected_completion_at is not None:
            self._expected_completion_at += timedelta(seconds=self.break_minutes * 60)
        return True

    def _apply_pause_to_completion_estimate(self, wall_now: datetime | None = None) -> None:
        if self._pause_started_at is None:
            return
        current_time = datetime.now() if wall_now is None else wall_now
        if self._expected_completion_at is not None:
            self._expected_completion_at += current_time - self._pause_started_at
        self._pause_started_at = None

    def pause(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        self._timer.pause(now=now)
        if not self._finished:
            self._pause_started_at = datetime.now() if wall_now is None else wall_now

    def resume(self, now: float | None = None, wall_now: datetime | None = None) -> None:
        if not self._finished:
            current_time = datetime.now() if wall_now is None else wall_now
            if self._pause_started_at is not None and self._expected_completion_at is not None:
                self._expected_completion_at += current_time - self._pause_started_at
                self._pause_started_at = None
            self._timer.resume(now=now)

    def expected_completion_at(self, now: datetime | None = None) -> datetime | None:
        if self._expected_completion_at is None:
            return None
        if self._pause_started_at is None:
            return self._expected_completion_at
        current_time = datetime.now() if now is None else now
        return self._expected_completion_at + (current_time - self._pause_started_at)

    def finish_early(self) -> int | None:
        if self._finished:
            return None
        self._finished = True
        if self.phase == "focus":
            return self._timer.productive_minutes
        return None

    @property
    def total_minutes(self) -> int:
        return self._timer.total_minutes

    @property
    def elapsed_seconds(self) -> float:
        return self._timer.elapsed_seconds

    @property
    def remaining_seconds(self) -> int:
        return self._timer.remaining_seconds

    @property
    def time_until_completion_seconds(self) -> int:
        if not self._started or self._finished:
            return 0

        future_cycles = self.cycles - self.current_cycle
        if self.phase == "focus":
            future_seconds = future_cycles * (self.focus_minutes + self.break_minutes) * 60
        elif self._held_focus_timer is not None:
            future_seconds = future_cycles * (self.focus_minutes + self.break_minutes) * 60
        else:
            future_seconds = (
                future_cycles * self.focus_minutes
                + max(future_cycles - 1, 0) * self.break_minutes
            ) * 60
        held_focus_seconds = (
            self._held_focus_timer.remaining_seconds if self._held_focus_timer is not None else 0
        )
        return self.remaining_seconds + held_focus_seconds + future_seconds

    @property
    def productive_minutes(self) -> int:
        return self._timer.productive_minutes

    @property
    def running(self) -> bool:
        return self._timer.running

    @property
    def started(self) -> bool:
        return self._started

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def has_unsaved_work(self) -> bool:
        return self._started and not self._finished and (
            self._timer.running
            or self.phase == "break"
            or (self.phase == "focus" and self._timer.elapsed_seconds > 0)
        )
