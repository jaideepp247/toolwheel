"""Render an SVG to PNG with gdk-pixbuf (librsvg). ImageMagick's built-in SVG reader
drops gradients and other features. Run as a script, so a bad file can't hang the app:

    python3 svg.py INPUT.svg OUTPUT.png
"""

from __future__ import annotations

import sys

SCALE = 2  # SVG sizes are nominal; twice that looks sharp without being huge
MAX_SIDE = 8192
FALLBACK_SIDE = 1024  # no usable width/height in the file


def target_size(width: int, height: int) -> tuple[int, int]:
    if width <= 0 or height <= 0:
        return FALLBACK_SIDE, FALLBACK_SIDE
    scale = min(SCALE, MAX_SIDE / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def render(src: str, dst: str) -> None:
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    if not any(fmt.get_name() == "svg" for fmt in GdkPixbuf.Pixbuf.get_formats()):
        sys.exit("SVG support is missing. Install the librsvg2-common package.")
    _format, width, height = GdkPixbuf.Pixbuf.get_file_info(src)
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(src, *target_size(width, height), True)
    pixbuf.savev(dst, "png", [], [])


if __name__ == "__main__":
    try:
        render(sys.argv[1], sys.argv[2])
    except Exception as exc:
        sys.exit(f"Could not read this SVG: {exc}")
