# Atomic

Atomic is a Linux terminal productivity timer CLI.

## Installation

```bash
cd /home/runner/work/atomic/atomic
python -m pip install -e .
```

## Commands

```bash
atomic timer
atomic today
atomic progress
atomic progress <subject>
atomic refresh
```

## Timer controls (`atomic timer`)

- `Ctrl+T`: set/change duration in minutes (starts a new session)
- `m`: switch between regular and cycle timer modes (only while idle)
- In cycle mode, `Ctrl+T` asks for focus duration, number of cycles, and break duration; completed focus intervals save separately and breaks are excluded.
- In cycle mode, `s` during the first 10 seconds of an unused break skips it and starts the next focus interval. `r` during the first half of that focus interval pauses it and starts the regular break; the focus interval resumes afterward with its elapsed time preserved. This can be used once per cycle timer run. Both windows use wall-clock time, so pausing does not extend them.
- The timer displays an expected completion date and time; this estimate moves later while the timer is paused.
- Place `finish.mp3` and `break_finish.mp3` in the project directory. Focus/regular timer completion plays `finish.mp3`; cycle breaks play `break_finish.mp3`. Playback uses the first available `ffplay`, `mpg123`, `mpv`, or `cvlc` command.
- `Ctrl+O`: choose subject (or unassigned)
- `Space`: pause/resume
- `d`: while paused, finish/save current session
- `b`: cycle background animation mode (`off` → `rain` → `astro`)
- `q`: request exit; unfinished sessions require confirmation and are discarded if confirmed

Session accounting rules:

- Paused time is excluded from productive time.
- Completed productive time is stored as whole minutes using truncation (`floor`).
- Sessions auto-save when countdown reaches zero.
- Sessions can also be saved early with `d` while paused.
- In cycle mode, `d` saves the paused focus interval and stops the cycle timer; completed focus intervals are already saved, and break time is never logged.
- The timer screen uses a two-pane layout: a larger top animation pane and a lower info/control pane.
- Countdown is rendered in a 3-line Future-style ASCII font in the lower pane.
- Background animations are non-blocking, text-only, and cosmetic; they do not affect timing/accounting behavior.

## Data storage

Runtime files are created in the project directory:

- `atomic.json`
- `subjects/*.md`

`atomic.json` schema:

```json
{
  "subjects": {
    "Python": {
      "Name": "Python",
      "Time_spent": 90,
      "md_link": "subjects/python.md",
      "done": 50.0
    }
  },
  "logs": {
    "2026-10-24": {
      "Python": 90,
      "null": 30
    }
  }
}
```

Notes:

- Subject field names are exactly: `Name`, `Time_spent`, `md_link`, `done`.
- Minutes are stored as integers.
- Unassigned sessions are logged under the `null` key.
- Same-day repeated sessions aggregate by subject.
- `Time_spent` increases when a subject session is saved.
- JSON writes are atomic (temp file + replace), and malformed/missing JSON falls back safely.

## Markdown subject format and refresh

Put subject markdown files under `subjects/`.

Example (`subjects/sample.md`):

```md
# Sample Subject

- [ ] Define goals
- [x] Start first focused session
- [ ] Review progress weekly
```

`atomic refresh` behavior:

- Scans `subjects/**/*.md`.
- Uses first H1 (`# ...`) as subject name; otherwise filename stem.
- Updates/creates subject entries with `md_link` and `done`.
- Computes `done` as `(completed/total) * 100`, rounded to 2 decimals.
- Zero-task files get `done = 0.0`.
- Removes subjects whose markdown files no longer exist.
- Preserves all historical `logs` even when subjects are removed.
- If two markdown files resolve to the same subject name, the first discovered file (sorted path order) wins and later duplicates are skipped with a message.

## Display behavior

### `atomic progress`

Shows all subjects with name, progress bar, percent, and total time.

### `atomic progress <subject>`

- Case-insensitive subject match.
- Prints progress bar first, then total time.
- Unknown subject returns a non-zero exit code.

### `atomic today`

- Shows today's logged work (`logs[YYYY-MM-DD]`).
- Converts minutes to `h/m` display.
- Displays `null` as `Unassigned`.
- Includes total.
- Prints an empty-state message when no work exists for today.

## Development

Run tests:

```bash
pytest -q
```
