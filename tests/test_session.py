import datetime as dt

from atomic_app.session import CycleSession, TimerSession
from atomic_app.timer_ui import _format_expected_completion


def test_paused_time_is_not_counted() -> None:
    session = TimerSession(total_minutes=2)
    session.start(now=0.0)
    session.tick(now=30.0)
    session.pause(now=30.0)
    session.tick(now=90.0)
    assert int(session.elapsed_seconds) == 30

    session.resume(now=90.0)
    session.tick(now=120.0)
    assert int(session.elapsed_seconds) == 60
    assert session.productive_minutes == 1


def test_cycle_saves_focus_intervals_and_excludes_paused_break_time() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=2, subject="Python")
    cycle.start(now=0.0)

    assert cycle.tick(now=60.0) == 1
    assert cycle.phase == "break"
    cycle.pause(now=90.0)
    assert cycle.tick(now=150.0) is None
    cycle.resume(now=150.0)
    assert cycle.tick(now=240.0) is None
    assert cycle.phase == "focus"
    assert cycle.current_cycle == 2

    assert cycle.tick(now=300.0) == 1
    assert cycle.finished


def test_cycle_can_finish_early_from_a_paused_focus_interval() -> None:
    cycle = CycleSession(focus_minutes=25, break_minutes=5, cycles=4)
    cycle.start(now=0.0)
    cycle.pause(now=125.0)

    assert cycle.finish_early() == 2
    assert cycle.finished


def test_cycle_without_break_starts_the_next_focus_interval_immediately() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=0, cycles=2)
    cycle.start(now=0.0)

    assert cycle.tick(now=60.0) == 1
    assert cycle.current_cycle == 2
    assert cycle.phase == "focus"
    assert cycle.running
    assert cycle.tick(now=120.0) == 1
    assert cycle.finished


def test_cycle_skip_and_regain_preserves_focus_and_is_once_per_run() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=3)
    cycle.start(now=0.0)
    assert cycle.tick(now=60.0) == 1
    assert cycle.phase == "break"
    assert cycle.can_skip_break_and_regain(now=69.9)
    assert not cycle.can_skip_break_and_regain(now=70.0)

    assert cycle.skip_break_and_regain(now=65.0)
    assert cycle.current_cycle == 2
    assert cycle.phase == "focus"
    assert cycle.can_regain_break(now=94.9)
    assert not cycle.can_regain_break(now=95.0)

    assert cycle.regain_break(now=80.0)
    assert cycle.phase == "break"
    assert cycle.current_cycle == 2
    assert cycle.time_until_completion_seconds == 225

    assert cycle.tick(now=140.0) is None
    assert cycle.phase == "focus"
    assert cycle.current_cycle == 2
    assert cycle.elapsed_seconds == 15
    assert cycle.tick(now=185.0) == 1
    assert cycle.phase == "break"
    assert cycle.current_cycle == 2
    assert not cycle.can_skip_break_and_regain(now=185.0)


def test_cycle_skip_and_regain_windows_expire_while_paused() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=2)
    cycle.start(now=0.0)
    assert cycle.tick(now=60.0) == 1
    cycle.pause(now=61.0)
    assert not cycle.can_skip_break_and_regain(now=70.0)

    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=2)
    cycle.start(now=0.0)
    assert cycle.tick(now=60.0) == 1
    assert cycle.skip_break_and_regain(now=65.0)
    cycle.pause(now=70.0)
    assert cycle.can_regain_break(now=94.9)
    assert not cycle.can_regain_break(now=95.0)


def test_cycle_skip_consumes_allowance_even_without_regaining_break() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=3)
    cycle.start(now=0.0)
    assert cycle.tick(now=60.0) == 1
    assert cycle.skip_break_and_regain(now=65.0)
    assert cycle.tick(now=125.0) == 1
    assert cycle.phase == "break"
    assert not cycle.can_skip_break_and_regain(now=125.0)


def test_time_until_completion_includes_unfinished_cycles_and_breaks() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=2)
    cycle.start(now=0.0)

    assert cycle.time_until_completion_seconds == 180
    assert cycle.tick(now=60.0) == 1
    assert cycle.phase == "break"
    assert cycle.time_until_completion_seconds == 120

    cycle.tick(now=90.0)
    assert cycle.time_until_completion_seconds == 90


def test_expected_completion_moves_later_while_paused() -> None:
    session = TimerSession(total_minutes=10)
    now = dt.datetime(2026, 12, 19, 9, 0)
    session.start(now=0.0, wall_now=now)
    initial_estimate = _format_expected_completion(session, now)

    session.pause(now=60.0, wall_now=now + dt.timedelta(minutes=1))
    paused_estimate = _format_expected_completion(session, now + dt.timedelta(minutes=5))
    session.resume(now=300.0, wall_now=now + dt.timedelta(minutes=5))
    resumed_estimate = _format_expected_completion(session, now + dt.timedelta(minutes=10))

    assert initial_estimate == "09:10"
    assert paused_estimate == "09:14"
    assert resumed_estimate == "09:14"


def test_cycle_eta_stays_fixed_while_running_and_advances_while_paused() -> None:
    cycle = CycleSession(focus_minutes=1, break_minutes=1, cycles=2)
    now = dt.datetime(2026, 12, 19, 9, 0)
    cycle.start(now=0.0, wall_now=now)

    assert _format_expected_completion(cycle, now + dt.timedelta(seconds=30)) == "09:03"
    cycle.pause(now=30.0, wall_now=now + dt.timedelta(seconds=30))
    assert _format_expected_completion(cycle, now + dt.timedelta(seconds=90)) == "09:04"
    cycle.resume(now=90.0, wall_now=now + dt.timedelta(seconds=90))
    assert _format_expected_completion(cycle, now + dt.timedelta(minutes=5)) == "09:04"
