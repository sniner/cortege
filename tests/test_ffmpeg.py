import logging
import shutil
from pathlib import Path

import pytest
from conftest import Library

from cortege import ffmpeg
from cortege.cli import main

REAL = shutil.which("ffmpeg")

pytestmark = pytest.mark.skipif(not REAL, reason="needs ffmpeg")


def replace(folder: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> Path:
    """Put a script before ffmpeg in the PATH. It goes on with the real one."""
    program = folder / "bin" / "ffmpeg"
    program.parent.mkdir()
    program.write_text(f'#!/bin/sh\n{script}\nexec "{REAL}" "$@"\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(program.parent), prepend=":")
    return program


def without(option: str, answer: str) -> str:
    return f'case "$*" in *{option}*) echo "{answer}" >&2; exit 1;; esac'


def test_ffmpeg_can_do_everything() -> None:
    assert ffmpeg.problems() == []


def test_missing_encoder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    said = "[aost#0:0 @ 0x7f] Unknown encoder 'libmp3lame'\nError opening output files"
    replace(tmp_path, monkeypatch, without("libmp3lame", said))
    assert ffmpeg.problems() == [
        "ffmpeg cannot make the MP3 streams: Unknown encoder 'libmp3lame'"
    ]


def test_failure_without_a_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replace(tmp_path, monkeypatch, without("ebur128", "Input #0, wav"))
    assert ffmpeg.problems() == [
        "ffmpeg cannot convert inserted files: it ended with code 1"
    ]


def test_ffmpeg_that_does_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replace(tmp_path, monkeypatch, "exit 0")
    assert len(ffmpeg.problems()) == 4


def test_ffmpeg_that_hangs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ffmpeg, "PATIENCE", 2.0)
    replace(tmp_path, monkeypatch, 'case "$*" in *mp3*pipe*) exec sleep 60;; esac')
    assert ffmpeg.problems() == [
        "ffmpeg cannot make the MP3 streams: it was not done after 2 seconds"
    ]


def test_serve_does_not_start(
    library: Library,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    program = replace(tmp_path, monkeypatch, without("hls", "Unknown option"))
    data = tmp_path / "new"
    with caplog.at_level(logging.ERROR):
        command = ["--library", str(library.root), "serve", "--data", str(data)]
        assert main(command) == 2
    assert "cannot make the HLS streams: Unknown option" in caplog.text
    assert str(program) in caplog.text
    assert not data.exists()
