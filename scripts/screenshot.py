#!/usr/bin/env python3
# ruff: noqa: I001
"""Render the wheel to a PNG for README screenshots and visual checks. Opens a borderless
window briefly and renders it with the window's own GPU renderer (what users see):

    python3 scripts/screenshot.py photo.png out.png --state choose --theme dark
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import toolwheel.ui  # noqa: E402,F401  (pins GI versions; keep before gi.repository)

from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from toolwheel.core.capabilities import Capabilities  # noqa: E402
from toolwheel.core.config import Options  # noqa: E402
from toolwheel.core.jobs import JobQueue  # noqa: E402
from toolwheel.operations import load_registry  # noqa: E402


class FakeApp:
    def __init__(self):
        self.caps = Capabilities()
        self.registry = load_registry(extra=("toolwheel.ui.actions",))
        self.options = Options()
        self.queue = JobQueue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--state", default="choose", choices=["drop", "choose", "running", "done", "error", "sub"])
    ap.add_argument("--theme", default="dark", choices=["dark", "light"])
    ap.add_argument("--background", type=Path)
    ap.add_argument("--category", default="convert", choices=["convert", "tool", "action"])
    ap.add_argument("--select", type=int, default=1)
    ap.add_argument("--size", default="1000x760")
    ap.add_argument("--progress", type=float, default=0.62)
    args = ap.parse_args()

    Adw.init()
    style = Adw.StyleManager.get_default()
    style.set_color_scheme(Adw.ColorScheme.FORCE_DARK if args.theme == "dark" else Adw.ColorScheme.FORCE_LIGHT)
    css = Gtk.CssProvider()
    css.load_from_path(str(Path(__file__).resolve().parent.parent / "src/toolwheel/ui/style.css"))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    from toolwheel.core.registry import Category
    from toolwheel.ui import wheel as W
    from toolwheel.ui.view import WheelView

    # Skip animations and render their final values.
    W.Wheel.play_appear = lambda self: setattr(self, "_appear", 1.0)
    W.Wheel._ensure_tick = lambda self: setattr(
        self, "_hl", [1.0 if i == self.selected else 0.0 for i in range(len(self.items))])

    width, height = map(int, args.size.split("x"))
    win = Gtk.Window(default_width=width, default_height=height, decorated=False)
    win.add_css_class("toolwheel")
    win.add_css_class("overlay")
    if args.theme == "light":
        win.add_css_class("light")
    stack = Gtk.Overlay()
    if args.background:
        pic = Gtk.Picture.new_for_filename(str(args.background))
        pic.set_content_fit(Gtk.ContentFit.COVER)
        stack.set_child(pic)
    scrim = Gtk.Box()
    scrim.add_css_class("scrim")
    stack.add_overlay(scrim)
    view = WheelView(FakeApp(), "overlay")
    stack.add_overlay(view)
    win.set_child(stack)
    provider = Gtk.CssProvider()
    provider.load_from_string(
        ".scrim { background: radial-gradient(circle at center, alpha(black,0.22), alpha(black,0.58)); }"
        if args.theme == "dark" else
        ".scrim { background: radial-gradient(circle at center, alpha(white,0.20), alpha(white,0.55)); }"
    )
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, 900)

    if args.state != "drop":
        view.open_files([args.file.resolve()])
        view.show_category(Category(args.category))
        view.wheel.set_selected(args.select)
        if args.state == "sub":
            groups = [i for i, it in enumerate(view.items) if it.is_group]
            if groups:
                view.wheel.set_selected(groups[0])
                view.activate(groups[0])
        elif args.state == "running":
            view.wheel.set_state(W.RUNNING)
            view.wheel.set_progress(args.progress)
            view.wheel.set_text(f"{round(args.progress * 100)}%", "Working…")
            view.tabs.set_visible(False)
            view.footer.set_visible_child_name("running")
        elif args.state in ("done", "error"):
            view._outputs = [args.file]
            view._last_error = "magick: no decode delegate for this image format"
            view._show_message(W.DONE if args.state == "done" else W.ERROR,
                               "Done" if args.state == "done" else "Failed",
                               f"Saved {args.file.stem}.webp" if args.state == "done" else "no decode delegate")
    win.present()
    loop = GLib.MainLoop()

    tries = [0]

    def wheel_drawn() -> bool:
        w = view.wheel
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(w).snapshot(snap, w.get_width(), w.get_height())
        node = snap.to_node()
        if node is None:
            return False
        from toolwheel.ui.glass import rect

        tex = win.get_renderer().render_texture(node, rect(0, 0, w.get_width(), w.get_height()))
        down = Gdk.TextureDownloader.new(tex)
        down.set_format(Gdk.MemoryFormat.R8G8B8A8)
        data, stride = down.download_bytes()
        raw = data.get_data()
        x, y = w.get_width() // 2, int(w.get_height() * 0.2)  # a point on the ring
        return raw[y * stride + x * 4 + 3] > 0

    def capture():
        tries[0] += 1
        waiting_thumb = args.state in ("choose", "sub") and view.wheel.thumbnail is None and tries[0] < 15
        if stack.get_width() == 0 or waiting_thumb:
            return GLib.SOURCE_CONTINUE
        if not wheel_drawn() and tries[0] < 40:  # headless frames are lazy; nudge and retry
            view.wheel.queue_draw()
            return GLib.SOURCE_CONTINUE
        paintable = Gtk.WidgetPaintable.new(stack)
        snap = Gtk.Snapshot()
        paintable.snapshot(snap, stack.get_width(), stack.get_height())
        node = snap.to_node()
        texture = None
        if node is not None:
            from toolwheel.ui.glass import rect

            viewport = rect(0, 0, stack.get_width(), stack.get_height())
            texture = win.get_renderer().render_texture(node, viewport)
        if texture is None:
            if tries[0] < 30:
                return GLib.SOURCE_CONTINUE
            print("screenshot: nothing rendered", file=sys.stderr)
            loop.quit()
            return GLib.SOURCE_REMOVE
        png = texture.save_to_png_bytes().get_data()
        if len(png) < 20_000 and tries[0] < 30:  # a blank frame; the real one is coming
            view.wheel.queue_draw()
            return GLib.SOURCE_CONTINUE
        args.out.write_bytes(png)
        print(args.out)
        loop.quit()
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(400, capture)
    loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
