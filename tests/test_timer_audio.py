import subprocess
from pathlib import Path

from atomic_app import timer_audio


def test_play_completion_sound_reports_missing_file(tmp_path: Path) -> None:
    process, error = timer_audio.play_completion_sound(tmp_path, "finish.mp3")

    assert process is None
    assert error is not None
    assert "finish.mp3" in error


def test_play_completion_sound_uses_available_player_non_blockingly(
    tmp_path: Path, monkeypatch
) -> None:
    audio_file = tmp_path / "break_finish.mp3"
    audio_file.touch()
    calls: list[tuple[list[str], dict[str, object]]] = []

    class FakeProcess:
        pass

    fake_process = FakeProcess()

    def which(player: str) -> str | None:
        return "/usr/bin/mpg123" if player == "mpg123" else None

    def popen(command: list[str], **kwargs: object) -> FakeProcess:
        calls.append((command, kwargs))
        return fake_process

    monkeypatch.setattr(timer_audio.shutil, "which", which)
    monkeypatch.setattr(timer_audio.subprocess, "Popen", popen)

    process, error = timer_audio.play_completion_sound(tmp_path, "break_finish.mp3")

    assert process is fake_process
    assert error is None
    assert calls == [
        (
            ["/usr/bin/mpg123", "-q", str(audio_file)],
            {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL},
        )
    ]
