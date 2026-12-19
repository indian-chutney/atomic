from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def _player_command(player: str, executable: str, audio_path: Path) -> list[str]:
    if player == "ffplay":
        return [executable, "-nodisp", "-autoexit", "-loglevel", "quiet", str(audio_path)]
    if player == "mpg123":
        return [executable, "-q", str(audio_path)]
    if player == "mpv":
        return [executable, "--no-video", "--really-quiet", str(audio_path)]
    return [executable, "--play-and-exit", "--quiet", str(audio_path)]


def play_completion_sound(
    base_path: Path, filename: str
) -> tuple[subprocess.Popen[bytes] | None, str | None]:
    audio_path = base_path / filename
    if not audio_path.is_file():
        return None, f"Audio file not found: {audio_path}"

    for player in ("ffplay", "mpg123", "mpv", "cvlc"):
        executable = shutil.which(player)
        if executable is None:
            continue
        try:
            process = subprocess.Popen(
                _player_command(player, executable, audio_path),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            return None, f"Could not play {filename}: {error}"
        return process, None

    return None, "Install ffplay, mpg123, mpv, or cvlc to play timer sounds."
