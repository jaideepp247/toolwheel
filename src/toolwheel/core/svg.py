"""Render an SVG to PNG with librsvg. ImageMagick's built-in SVG reader drops gradients
and other features.

``rsvg-convert`` does it when installed. Otherwise this file runs as a script and uses
gdk-pixbuf; that needs a desktop session on newer GNOME, where images are decoded in a
sandboxed helper process:

    python3 svg.py INPUT.svg OUTPUT.png
"""

from __future__ import annotations

import sys

SCALE = 2  # SVG sizes are nominal; twice that looks sharp without being huge
MAX_SIDE = 8192
FALLBACK_SIDE = 1024  # no usable width/height in the file


def command(caps, src: str, dst: str) -> list[str]:
    if caps.has("rsvg-convert"):  # with --zoom, width and height are upper limits
        return [*caps.tool("rsvg-convert"), "--zoom", str(SCALE), "--width", str(MAX_SIDE),
                "--height", str(MAX_SIDE), "--keep-aspect-ratio", "--output", dst, src]
    return [sys.executable, __file__, src, dst]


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
        sys.exit("SVG support is missing. Install the librsvg2-bin package.")
    _format, width, height = GdkPixbuf.Pixbuf.get_file_info(src)
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(src, *target_size(width, height), True)
    pixbuf.savev(dst, "png", [], [])


if __name__ == "__main__":
    try:
        render(sys.argv[1], sys.argv[2])
    except Exception as exc:
        sys.exit(f"Could not read this SVG: {exc}")
