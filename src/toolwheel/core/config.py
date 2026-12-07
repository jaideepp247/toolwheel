"""User options, stored as JSON in ``$XDG_CONFIG_HOME/toolwheel/config.json``."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "toolwheel"


def cache_home() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "toolwheel"


@dataclass
class Options:
    output_dir: str = ""  # empty: next to the source file
    image_quality: int = 85
    video_crf: int = 23
    audio_bitrate: str = "192k"
    gif_fps: int = 12
    gif_width: int = 640
    pdf_dpi: int = 150
    auto_close_seconds: int = 4

    @classmethod
    def load(cls, path: Path | None = None) -> Options:
        path = path or config_home() / "config.json"
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        opts = cls()
        for key, value in data.items():
            if key in known and isinstance(value, type(getattr(opts, key))):
                setattr(opts, key, value)
        return opts

    def save(self, path: Path | None = None) -> None:
        path = path or config_home() / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n")
