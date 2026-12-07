"""Thumbnails for the wheel's centre: GNOME's thumbnail cache first (covers video and
PDF for free), then a direct decode for images. Decoding runs on a worker thread."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from pathlib import Path

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

THUMB_DIRS = ("x-large", "large", "normal")
MAX_DIRECT_BYTES = 80 * 1024 * 1024


def symbolic_icon_for(path: Path) -> str:
    if path.is_dir():
        return "folder-symbolic"
    ctype, _ = Gio.content_type_guess(str(path), None)
    icon = Gio.content_type_get_symbolic_icon(ctype)
    names = icon.get_names() if isinstance(icon, Gio.ThemedIcon) else []
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    return next((n for n in names if theme.has_icon(n)), "text-x-generic-symbolic")


def _cached_thumbnail(path: Path) -> Path | None:
    uri = Gio.File.new_for_path(str(path)).get_uri()
    digest = hashlib.md5(uri.encode()).hexdigest()
    base = Path(GLib.get_user_cache_dir()) / "thumbnails"
    for flavor in THUMB_DIRS:
        candidate = base / flavor / f"{digest}.png"
        if candidate.exists():
            return candidate
    return None


def _load_square(path: Path, size: int) -> GdkPixbuf.Pixbuf | None:
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size * 2, size * 2, True)
    pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
    w, h = pixbuf.get_width(), pixbuf.get_height()
    side = min(w, h)
    square = pixbuf.new_subpixbuf((w - side) // 2, (h - side) // 2, side, side)
    return square.scale_simple(size * 2, size * 2, GdkPixbuf.InterpType.BILINEAR)


def _to_texture(pixbuf: GdkPixbuf.Pixbuf) -> Gdk.Texture:
    fmt = Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(pixbuf.get_width(), pixbuf.get_height(), fmt,
                                 pixbuf.read_pixel_bytes(), pixbuf.get_rowstride())


def load_async(path: Path, size: int, callback: Callable[[Gdk.Texture | None], None]) -> None:
    def work():
        pixbuf = None
        try:
            source = _cached_thumbnail(path)
            if source is None and path.is_file() and path.stat().st_size <= MAX_DIRECT_BYTES:
                ctype, _ = Gio.content_type_guess(str(path), None)
                if Gio.content_type_is_a(ctype, "image/*") or ctype.startswith("image/"):
                    source = path
            if source is not None:
                pixbuf = _load_square(source, size)
        except GLib.Error:
            pixbuf = None
        GLib.idle_add(lambda: callback(_to_texture(pixbuf) if pixbuf else None) or GLib.SOURCE_REMOVE,
                      priority=GLib.PRIORITY_DEFAULT)

    threading.Thread(target=work, daemon=True).start()
