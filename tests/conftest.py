from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from toolwheel.core.capabilities import Capabilities
from toolwheel.core.config import Options
from toolwheel.operations import load_registry


class StubCaps(Capabilities):
    """Pretends every tool is installed at /usr/bin/<name>."""

    def __init__(self, missing: tuple[str, ...] = ()):
        super().__init__(which=lambda exe: None if exe in missing else f"/usr/bin/{exe}")
        self._missing = set(missing)

    def magick_reads(self, ext: str) -> bool:
        return True

    def magick_writes(self, ext: str) -> bool:
        return True


@pytest.fixture
def stub_caps():
    return StubCaps()


@pytest.fixture(scope="session")
def registry():
    return load_registry()


@pytest.fixture(scope="session")
def real_caps():
    return Capabilities()


@pytest.fixture
def options(tmp_path):
    return Options()


@pytest.fixture
def samples(tmp_path) -> dict[str, Path]:
    """Tiny sample files, generated so the repo carries no binaries."""
    out: dict[str, Path] = {}
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        png = tmp_path / "photo.png"
        subprocess.run([magick, "-size", "64x48", "gradient:teal-violet", png], check=True)
        out["png"] = png
        pdf = tmp_path / "doc.pdf"
        subprocess.run([magick, png, pdf], check=True)
        out["pdf"] = pdf
        pdf2 = tmp_path / "doc2.pdf"
        shutil.copy(pdf, pdf2)
        out["pdf2"] = pdf2
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        mp4 = tmp_path / "clip.mp4"
        subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1", "-pix_fmt", "yuv420p",
                        "-shortest", mp4], check=True)
        out["mp4"] = mp4
    txt = tmp_path / "notes.txt"
    txt.write_text("Hello Toolwheel\n")
    out["txt"] = txt
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "a.txt").write_text("a")
    (folder / "sub").mkdir()
    (folder / "sub" / "b.txt").write_text("b")
    out["folder"] = folder
    return out
