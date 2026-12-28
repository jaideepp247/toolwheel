"""Detect which conversion backends are installed. Results are cached per process,
and ImageMagick's format list is cached on disk keyed by the binary's mtime."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from functools import cached_property

from .config import cache_home

# logical tool name -> candidate executables, in order of preference
TOOLS: dict[str, tuple[str, ...]] = {
    # magick-im7.* / convert-im6.*: the real names when distro alternatives aren't set up (snaps)
    "magick": ("magick", "magick-im7.q16", "magick-im7.q16hdri", "convert", "convert-im6.q16"),
    "rsvg-convert": ("rsvg-convert",),
    "ffmpeg": ("ffmpeg",),
    "ffprobe": ("ffprobe",),
    "gs": ("gs",),
    "pdftoppm": ("pdftoppm",),
    "pdftotext": ("pdftotext",),
    "pdfunite": ("pdfunite",),
    "pdfseparate": ("pdfseparate",),
    "qpdf": ("qpdf",),
    "soffice": ("soffice", "libreoffice"),
    "pandoc": ("pandoc",),
    "ebook-convert": ("ebook-convert",),
    "7z": ("7z", "7zz", "7za"),
}

# Shown in "install X to unlock more" hints.
APT_PACKAGES = {
    "magick": "imagemagick",
    "rsvg-convert": "librsvg2-bin",
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
    "gs": "ghostscript",
    "pdftoppm": "poppler-utils",
    "pdftotext": "poppler-utils",
    "pdfunite": "poppler-utils",
    "pdfseparate": "poppler-utils",
    "qpdf": "qpdf",
    "soffice": "libreoffice",
    "pandoc": "pandoc",
    "ebook-convert": "calibre",
    "7z": "7zip",
}

IN_FLATPAK = os.path.exists("/.flatpak-info")


class Capabilities:
    def __init__(self, which: Callable[[str], str | None] = shutil.which):
        self._which = which
        self._resolved: dict[str, list[str] | None] = {}

    def _resolve(self, name: str) -> list[str] | None:
        if name in self._resolved:
            return self._resolved[name]
        argv = None
        for exe in TOOLS.get(name, (name,)):
            found = self._which(exe)
            if found:
                argv = [found]
                break
        if argv is None and IN_FLATPAK:
            argv = self._resolve_on_host(name)
        self._resolved[name] = argv
        return argv

    @staticmethod
    def _resolve_on_host(name: str) -> list[str] | None:
        for exe in TOOLS.get(name, (name,)):
            try:
                result = subprocess.run(
                    ["flatpak-spawn", "--host", "which", exe],
                    capture_output=True, text=True, timeout=3,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
            if result.returncode == 0:
                return ["flatpak-spawn", "--host", exe]
        return None

    def has(self, name: str) -> bool:
        return self._resolve(name) is not None

    def has_all(self, names) -> bool:
        return all(self.has(n) for n in names)

    def tool(self, name: str) -> list[str]:
        argv = self._resolve(name)
        if argv is None:
            raise LookupError(f"{name} is not installed")
        return list(argv)

    def missing(self, names) -> list[str]:
        return [n for n in names if not self.has(n)]

    # ImageMagick format support ------------------------------------------------

    @cached_property
    def _magick_formats(self) -> tuple[frozenset[str], frozenset[str]]:
        argv = self._resolve("magick")
        if argv is None:
            return frozenset(), frozenset()
        exe = argv[-1]
        cache = cache_home() / "magick-formats.json"
        try:
            stamp = f"{exe}:{os.stat(exe).st_mtime_ns}" if os.path.isabs(exe) else exe
        except OSError:
            stamp = exe
        try:
            data = json.loads(cache.read_text())
            if data.get("stamp") == stamp:
                return frozenset(data["read"]), frozenset(data["write"])
        except (OSError, ValueError, KeyError):
            pass
        read, write = parse_magick_formats(self._run([*argv, "-list", "format"]))
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"stamp": stamp, "read": sorted(read), "write": sorted(write)}))
        except OSError:
            pass
        return read, write

    @staticmethod
    def _run(argv: list[str]) -> str:
        try:
            return subprocess.run(argv, capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def magick_reads(self, ext: str) -> bool:
        read, _ = self._magick_formats
        return not read or ext.upper() in read or _MAGICK_NAMES.get(ext, "") in read

    def magick_writes(self, ext: str) -> bool:
        _, write = self._magick_formats
        return not write or ext.upper() in write or _MAGICK_NAMES.get(ext, "") in write


_MAGICK_NAMES = {"jpg": "JPEG", "tiff": "TIFF", "heic": "HEIC", "jxl": "JXL"}


def parse_magick_formats(text: str) -> tuple[frozenset[str], frozenset[str]]:
    """Parse ``magick -list format``; lines look like ``     PNG* PNG       rw-   Portable...``."""
    read, write = set(), set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        name, mode = parts[0].rstrip("*"), parts[2]
        if len(mode) != 3 or not set(mode) <= set("rw+-"):
            continue
        if mode[0] == "r":
            read.add(name.upper())
        if mode[1] == "w":
            write.add(name.upper())
    return frozenset(read), frozenset(write)
