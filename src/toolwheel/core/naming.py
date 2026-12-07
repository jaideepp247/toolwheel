"""Output naming. Never overwrite: ``photo.webp`` → ``photo (1).webp`` → ``photo (2).webp``."""

from __future__ import annotations

import os
from pathlib import Path

from .formats import split_name


def output_name(stem: str, ext: str | None, suffix: str = "") -> str:
    name = f"{stem} ({suffix})" if suffix else stem
    return f"{name}.{ext}" if ext else name


def unique_path(path: Path) -> Path:
    if not path.exists() and not path.is_symlink():
        return path
    stem, ext = split_name(path.name)
    if path.is_dir():
        stem, ext = path.name, ""
    n = 1
    while True:
        candidate = path.with_name(f"{stem} ({n}).{ext}" if ext else f"{stem} ({n})")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        n += 1


def downloads_dir() -> Path:
    xdg = os.environ.get("XDG_DOWNLOAD_DIR")
    if xdg:
        return Path(xdg)
    home = Path.home()
    downloads = home / "Downloads"
    return downloads if downloads.is_dir() else home


def output_dir_for(src: Path, preferred: str = "") -> Path:
    """Folder to write results into: the configured folder, else beside the source."""
    if preferred:
        target = Path(preferred).expanduser()
        if target.is_dir() and os.access(target, os.W_OK):
            return target
    parent = src.parent
    if os.access(parent, os.W_OK):
        return parent
    return downloads_dir()
