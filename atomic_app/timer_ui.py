from __future__ import annotations

import curses
import datetime as dt
import subprocess
import time
from pathlib import Path

from atomic_app.session import CycleSession, TimerSession
from atomic_app.storage import add_session, load_data
from atomic_app.timer_audio import play_completion_sound
from atomic_app.timer_visuals import BackgroundAnimator, clip_text, format_countdown, render_ascii_countdown, split_layout

CTRL_T = 20
CTRL_O = 15


def _build_palette() -> dict[str, int]:
    palette = {"base": curses.A_NORMAL, "bright": curses.A_BOLD, "dim": curses.A_NORMAL}
    if not curses.has_colors():
        return palette
    try:
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_WHITE, -1)
        base = curses.color_pair(1)
        palette["base"] = base
        palette["bright"] = base | curses.A_BOLD
        palette["dim"] = base
    except curses.error:
        return palette
    return palette


def _draw_box(stdscr: curses.window, title: str, lines: list[str]) -> None:
    h, w = stdscr.getmaxyx()
    box_h = min(max(len(lines) + 4, 7), h - 2)
    box_w = min(max(max((len(line) for line in lines), default=20) + 4, len(title) + 4), w - 2)
    y = (h - box_h) // 2
    x = (w - box_w) // 2

    win = curses.newwin(box_h, box_w, y, x)
    win.box()
    win.addstr(0, 2, f" {title} "[: box_w - 4])
    for idx, line in enumerate(lines[: box_h - 4]):
        win.addstr(2 + idx, 2, line[: box_w - 4])
    win.refresh()


def _prompt_minutes(stdscr: curses.window) -> int | None:
    curses.echo()
    curses.curs_set(1)
    h, w = stdscr.getmaxyx()
    prompt = "Duration in minutes: "
    win_w = min(max(len(prompt) + 12, 30), w - 2)
    win = curses.newwin(5, win_w, max((h - 5) // 2, 0), max((w - win_w) // 2, 0))
    win.box()
    win.addstr(1, 2, prompt)
    win.refresh()

    try:
        value = win.getstr(1, len(prompt) + 2, 8).decode("utf-8").strip()
        if not value:
            return None
        minutes = int(value)
        return minutes if minutes > 0 else None
    except (ValueError, curses.error):
        return None
    finally:
        curses.noecho()
        curses.curs_set(0)


def _prompt_cycle_settings(stdscr: curses.window) -> tuple[int, int, int] | None:
    prompts = (
        "Focus duration (minutes): ",
        "Number of cycles: ",
        "Break duration (minutes): ",
    )
    h, w = stdscr.getmaxyx()
    win_h = 8
    win_w = min(max(max(map(len, prompts)) + 12, 38), w - 2)
    win = curses.newwin(win_h, win_w, max((h - win_h) // 2, 0), max((w - win_w) // 2, 0))
    win.box()
    win.addstr(0, 2, " Cycle timer ")
    win.addstr(5, 2, "Focus/cycles > 0; break >= 0.")

    values: list[int] = []
    curses.echo()
    curses.curs_set(1)
    try:
        for row, prompt in enumerate(prompts, start=1):
            win.addstr(row, 2, prompt)
            win.refresh()
            value = win.getstr(row, len(prompt) + 2, 8).decode("utf-8").strip()
            values.append(int(value))
        focus_minutes, cycles, break_minutes = values
        if focus_minutes <= 0 or cycles <= 0 or break_minutes < 0:
            return None
        return focus_minutes, cycles, break_minutes
    except (ValueError, UnicodeDecodeError, curses.error):
        return None
    finally:
        curses.noecho()
        curses.curs_set(0)


def _select_subject(stdscr: curses.window, subjects: list[str], selected: str | None) -> str | None:
    options = ["<Unassigned>", *subjects]
    index = 0
    if selected and selected in subjects:
        index = subjects.index(selected) + 1

    while True:
        h, w = stdscr.getmaxyx()
        win_h = min(max(len(options) + 4, 8), h - 2)
        win_w = min(max(max(len(item) for item in options) + 6, 30), w - 2)
        y = max((h - win_h) // 2, 0)
        x = max((w - win_w) // 2, 0)
        win = curses.newwin(win_h, win_w, y, x)
        win.keypad(True)
        win.box()
        win.addstr(0, 2, " Select subject ")

        start = max(index - (win_h - 4) + 1, 0)
        visible = options[start : start + (win_h - 4)]

        for row, option in enumerate(visible, start=0):
            option_index = start + row
            marker = "> " if option_index == index else "  "
            attr = curses.A_REVERSE if option_index == index else curses.A_NORMAL
            win.addstr(2 + row, 2, f"{marker}{option}"[: win_w - 4], attr)

        win.refresh()
        key = win.getch()

        if key in (curses.KEY_UP, ord("k")):
            index = (index - 1) % len(options)
        elif key in (curses.KEY_DOWN, ord("j")):
            index = (index + 1) % len(options)
        elif key in (10, 13, curses.KEY_ENTER):
            chosen = options[index]
            return None if chosen == "<Unassigned>" else chosen
        elif key in (27, ord("q")):
            return selected


def _confirm_exit(stdscr: curses.window, message: str = "The current unfinished session will be discarded.") -> bool:
    options = ["Yes, exit", "No, continue"]
    index = 1

    while True:
        h, w = stdscr.getmaxyx()
        box_h, box_w = 8, min(52, w - 2)
        y = max((h - box_h) // 2, 0)
        x = max((w - box_w) // 2, 0)
        win = curses.newwin(box_h, box_w, y, x)
        win.keypad(True)
        win.box()
        win.addstr(1, 2, "Exit timer?")
        win.addstr(2, 2, message[: box_w - 4])

        for idx, label in enumerate(options):
            attr = curses.A_REVERSE if idx == index else curses.A_NORMAL
            win.addstr(4 + idx, 4, label, attr)

        win.refresh()
        key = win.getch()

        if key in (curses.KEY_UP, curses.KEY_DOWN, 9):
            index = (index + 1) % len(options)
        elif key in (ord("y"), ord("Y")):
            return True
        elif key in (ord("n"), ord("N"), 27):
            return False
        elif key in (10, 13, curses.KEY_ENTER):
            return index == 0


def _safe_addstr(stdscr: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    h, w = stdscr.getmaxyx()
    if y < 0 or y >= h:
        return
    clipped_x, clipped_text = clip_text(text, x, w)
    if not clipped_text:
        return
    try:
        stdscr.addstr(y, clipped_x, clipped_text, attr)
    except curses.error:
        return


def _safe_addstr_sparse(stdscr: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    for index, ch in enumerate(text):
        if ch == " ":
            continue
        _safe_addstr(stdscr, y, x + index, ch, attr)


def _style_attr(style: str, palette: dict[str, int]) -> int:
    if style == "bright":
        return palette["bright"]
    if style == "dim":
        return palette["dim"]
    return palette["base"]


def _format_expected_completion(
    session: TimerSession | CycleSession, now: dt.datetime | None = None
) -> str:
    if not session.started:
        return "--"
    completion = session.expected_completion_at(now)
    return completion.strftime("%H:%M") if completion is not None else "--"


def _render_main(
    stdscr: curses.window,
    session: TimerSession | CycleSession,
    selected_subject: str | None,
    timer_mode: str,
    status: str,
    animator: BackgroundAnimator,
    palette: dict[str, int],
) -> None:
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    top, bottom = split_layout(h, w)

    animator.step(time.monotonic(), top.width, top.height)
    for cell in animator.cells(top.width, top.height):
        _safe_addstr(stdscr, top.y + cell.y, top.x + cell.x, cell.char, _style_attr(cell.style, palette))

    divider_y = max(bottom.y - 1, 0)
    _safe_addstr(stdscr, divider_y, bottom.x, "─" * bottom.width, palette["dim"])

    timer_label = timer_mode.title()
    if isinstance(session, CycleSession):
        timer_label = f"Cycle {session.current_cycle}/{session.cycles} - {session.phase.title()}"
    _safe_addstr(stdscr, bottom.y, bottom.x, f"Atomic Timer | {timer_label}", palette["bright"])

    ascii_lines = render_ascii_countdown(session.remaining_seconds)
    ascii_width = max((len(line) for line in ascii_lines), default=0)
    art_x = max(bottom.x + (bottom.width - ascii_width) // 2, bottom.x)
    for row, line in enumerate(ascii_lines):
        _safe_addstr_sparse(stdscr, bottom.y + 1 + row, art_x, line, palette["bright"])

    info_y = bottom.y + 5

    expected_completion = _format_expected_completion(session)
    _safe_addstr(
        stdscr,
        info_y,
        bottom.x,
        f"Remaining: {format_countdown(session.remaining_seconds)} | Expected completion: {expected_completion}",
        palette["bright"],
    )
    elapsed_label = "Elapsed productive time"
    if isinstance(session, CycleSession):
        elapsed_label = "Elapsed focus time" if session.phase == "focus" else "Break elapsed"
    _safe_addstr(stdscr, info_y + 1, bottom.x, f"{elapsed_label}: {format_countdown(int(session.elapsed_seconds))}", palette["base"])
    _safe_addstr(stdscr, info_y + 2, bottom.x, f"Subject: {selected_subject or 'Unassigned'}", palette["base"])

    mode = "Running" if session.running else "Paused"
    if session.finished:
        mode = "Completed"
    _safe_addstr(stdscr, info_y + 3, bottom.x, f"Status: {mode}", palette["base"])
    _safe_addstr(
        stdscr,
        info_y + 3,
        max(bottom.x, bottom.x + bottom.width - 24),
        f"Background: {animator.mode}",
        palette["base"],
    )

    if isinstance(session, CycleSession):
        controls = "Ctrl+T timer | m mode | Ctrl+O | Space pause | d save"
        if session.can_skip_break_and_regain():
            controls += " | s skip+regain"
        elif session.can_regain_break():
            controls += " | r regain"
    else:
        controls = "Ctrl+T start timer | m switch mode | Ctrl+O select subject | Space pause/resume | d save"
    _safe_addstr(stdscr, info_y + 4, bottom.x, controls, palette["dim"])

    if status:
        _safe_addstr(stdscr, info_y + 5, bottom.x, status, palette["base"])

    stdscr.refresh()


def _run(stdscr: curses.window, base_path: Path) -> int:
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.keypad(True)

    session = TimerSession(total_minutes=0)
    cycle_session: CycleSession | None = None
    timer_mode = "regular"
    selected_subject: str | None = None
    status = "Press Ctrl+T to start a timer; m switches timer mode."
    animator = BackgroundAnimator(mode="off")
    palette = _build_palette()
    audio_processes: list[subprocess.Popen[bytes]] = []

    def play_sound(filename: str) -> None:
        nonlocal status
        process, error = play_completion_sound(base_path, filename)
        if process is not None:
            audio_processes.append(process)
        if error:
            status = f"{status} Audio: {error}"

    while True:
        audio_processes[:] = [process for process in audio_processes if process.poll() is None]
        if cycle_session is not None:
            previous_phase = cycle_session.phase
            completed_minutes = cycle_session.tick()
            sound_to_play: str | None = None
            if completed_minutes is not None:
                today = dt.date.today().isoformat()
                add_session(base_path, today, cycle_session.subject, completed_minutes)
                status = f"Saved {completed_minutes} minute(s) for {cycle_session.subject or 'Unassigned'}."
                sound_to_play = "finish.mp3"
            elif previous_phase == "break" and cycle_session.phase == "focus":
                sound_to_play = "break_finish.mp3"
            if cycle_session.finished:
                cycle_session = None
                session = TimerSession(total_minutes=0, subject=selected_subject)
                status = "Cycle timer completed."
            if sound_to_play is not None:
                play_sound(sound_to_play)
        else:
            session.tick()
            if session.finished and session.started:
                today = dt.date.today().isoformat()
                add_session(base_path, today, session.subject, session.productive_minutes)
                status = f"Saved {session.productive_minutes} minute(s) for {session.subject or 'Unassigned'}."
                play_sound("finish.mp3")
                session = TimerSession(total_minutes=0, subject=selected_subject)

        active_session = cycle_session if cycle_session is not None else session
        _render_main(stdscr, active_session, selected_subject, timer_mode, status, animator, palette)

        try:
            key = stdscr.getch()
        except KeyboardInterrupt:
            return 130

        if key == -1:
            curses.napms(100)
            continue

        if key == CTRL_T:
            if timer_mode == "cycle":
                settings = _prompt_cycle_settings(stdscr)
                if settings is None:
                    status = "Cycle timer unchanged. Enter valid positive focus/cycle values and a non-negative break."
                else:
                    focus_minutes, cycles, break_minutes = settings
                    cycle_session = CycleSession(focus_minutes, break_minutes, cycles, selected_subject)
                    cycle_session.start()
                    status = f"Cycle timer started: {cycles} cycle(s), {focus_minutes} focus minute(s), {break_minutes} break minute(s)."
            else:
                minutes = _prompt_minutes(stdscr)
                if minutes is None:
                    status = "Duration unchanged. Enter a positive integer minute value."
                else:
                    session = TimerSession(total_minutes=minutes, subject=selected_subject)
                    session.start()
                    status = f"Timer started for {minutes} minute(s)."
        elif key == CTRL_O:
            data = load_data(base_path)
            subjects = sorted(data["subjects"].keys(), key=str.lower)
            selected_subject = _select_subject(stdscr, subjects, selected_subject)
            if cycle_session is None and (session.total_minutes == 0 or not session.started):
                session.subject = selected_subject
            status = f"Subject set to {selected_subject or 'Unassigned'}."
        elif key in (ord("s"), ord("S")):
            if cycle_session is not None and cycle_session.skip_break_and_regain():
                status = "Break skipped. Press r during the first half of this focus interval to regain it."
            elif cycle_session is None:
                status = "Skip + regain is only available in cycle mode."
            else:
                status = "Skip + regain is available only in the first 10 seconds of a cycle break, once per run."
        elif key in (ord("r"), ord("R")):
            if cycle_session is not None and cycle_session.regain_break():
                status = "Break regained. The current focus interval will resume afterward."
            elif cycle_session is None:
                status = "Regain break is only available in cycle mode."
            else:
                status = "Regain break is available only during the first half of the focus interval immediately after skipping a break."
        elif key == ord(" "):
            active_session = cycle_session if cycle_session is not None else session
            if active_session.total_minutes <= 0:
                status = "Set a duration first with Ctrl+T."
            elif active_session.running:
                active_session.pause()
                status = "Paused. Press Space to resume or d to save."
            elif not active_session.finished:
                active_session.resume()
                status = "Resumed."
        elif key in (ord("d"), ord("D")):
            if cycle_session is not None:
                if cycle_session.phase == "break":
                    status = "There is no focus interval to save during a break."
                elif cycle_session.running:
                    status = "Pause the timer before saving with d."
                else:
                    today = dt.date.today().isoformat()
                    minutes = cycle_session.finish_early()
                    add_session(base_path, today, cycle_session.subject, minutes or 0)
                    status = f"Saved {minutes or 0} minute(s) for {cycle_session.subject or 'Unassigned'}; cycle timer stopped."
                    cycle_session = None
                    session = TimerSession(total_minutes=0, subject=selected_subject)
            elif session.total_minutes <= 0 or not session.started:
                status = "No active session to save."
            elif session.running:
                status = "Pause the timer before saving with d."
            else:
                today = dt.date.today().isoformat()
                add_session(base_path, today, session.subject, session.productive_minutes)
                status = f"Saved {session.productive_minutes} minute(s) for {session.subject or 'Unassigned'}."
                session = TimerSession(total_minutes=0, subject=selected_subject)
        elif key in (ord("q"), ord("Q")):
            active_session = cycle_session if cycle_session is not None else session
            if active_session.has_unsaved_work:
                message = (
                    "Unfinished cycles will be discarded; completed focus intervals are saved."
                    if cycle_session is not None
                    else "The current unfinished session will be discarded."
                )
                if _confirm_exit(stdscr, message):
                    return 0
                status = "Exit canceled."
            else:
                return 0
        elif key in (ord("m"), ord("M")):
            if (cycle_session is not None and not cycle_session.finished) or session.started:
                status = "Finish or save the active timer before switching modes."
            else:
                timer_mode = "cycle" if timer_mode == "regular" else "regular"
                status = f"Timer mode: {timer_mode.title()}."
        elif key in (ord("b"), ord("B")):
            mode = animator.cycle_mode()
            status = f"Background mode: {mode}."
        elif key == curses.KEY_RESIZE:
            continue


def run_timer(base_path: Path) -> int:
    load_data(base_path)
    try:
        return curses.wrapper(_run, base_path)
    except KeyboardInterrupt:
        return 130
