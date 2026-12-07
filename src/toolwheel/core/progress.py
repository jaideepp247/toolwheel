"""Progress parsing for backends that report it."""

from __future__ import annotations


def parse_ffmpeg_line(line: str, duration: float) -> float | None:
    """Fraction done from one ``-progress pipe:1`` line, or None if it carries no time."""
    key, sep, value = line.partition("=")
    if not sep or duration <= 0:
        return None
    if key in ("out_time_us", "out_time_ms"):  # both are microseconds in practice
        try:
            return max(0.0, min(1.0, int(value) / 1_000_000 / duration))
        except ValueError:
            return None
    if key == "progress" and value.strip() == "end":
        return 1.0
    return None


def is_progress_line(line: str) -> bool:
    key, sep, _ = line.partition("=")
    return bool(sep) and key.replace("_", "").isalnum() and " " not in key
