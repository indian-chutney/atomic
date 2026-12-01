from atomic_app.session import CycleSession, TimerSession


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
