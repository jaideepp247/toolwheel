"""The application: single instance over D-Bus, so a second ``toolwheel FILE`` hands its
files to the running process and opens instantly. After the last window closes the
process lingers for a few minutes (and while jobs or a clipboard offer are alive)."""

from __future__ import annotations

import time
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .. import APP_ID, APP_NAME
from ..core.capabilities import Capabilities
from ..core.config import Options
from ..core.jobs import JobQueue
from ..core.registry import Category
from ..operations import load_registry

LINGER_SECONDS = 300
SELECTION_FRESH_S = 120


class ToolwheelApp(Adw.Application):
    def __init__(self, service: bool = False):
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if service:
            flags |= Gio.ApplicationFlags.IS_SERVICE
        super().__init__(application_id=APP_ID, flags=flags)
        if service:
            # Started at log-in (or by the Shell extension) and kept resident, so the
            # drag gesture never waits for Python and GTK to start. Idle cost is small.
            self.hold()
        GLib.set_application_name(APP_NAME)
        self._linger_id = 0
        self._lingering = False
        self._clipboard_holds: dict[Gdk.Clipboard, int] = {}

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.caps = Capabilities()
        self.registry = load_registry(extra=("toolwheel.ui.actions",))
        self.options = Options.load()
        self.queue = JobQueue()
        self.queue.connect("finished", self._on_queue_finished)
        self.connect("window-removed", self._on_window_removed)

        summon = Gio.SimpleAction.new("summon", GLib.VariantType.new("(sdd)"))
        summon.connect("activate", self._on_summon)
        self.add_action(summon)
        selection = Gio.SimpleAction.new("selection", GLib.VariantType.new("as"))
        selection.connect("activate", self._on_selection)
        self.add_action(selection)
        self._selection: tuple[float, list[Path]] = (0.0, [])
        hide = Gio.SimpleAction.new("hide", None)
        hide.connect("activate", self._on_hide)
        self.add_action(hide)

    def do_activate(self):
        self._present(overlay=False)

    def do_open(self, files, _n_files, _hint):
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        window = self._present(overlay=True)
        if paths:
            window.view.open_files(paths)

    def _present(self, overlay: bool):
        return self._window("overlay" if overlay else "dropzone", present=True)

    def _window(self, mode: str, present: bool):
        from .window import GlassWindow

        self._stop_linger()
        window = next((w for w in self.get_windows() if isinstance(w, GlassWindow) and w.mode == mode), None)
        if window is None:
            window = GlassWindow(self, mode)
        if present:
            window.present()
        return window

    # Shell extension: drag a file, tap a modifier ---------------------------------------

    def _on_summon(self, _action, param) -> None:
        ring, _x, _y = param.unpack()  # the extension positions the window itself
        try:
            category = Category(ring)
        except ValueError:
            category = Category.CONVERT
        from .view import dbg

        dbg("summon received")
        window = self._window("drag", present=False)
        if window.view.busy:  # a finished wheel from the last drag is still fading out
            window.destroy()
            window = self._window("drag", present=False)
        when, paths = self._selection
        fresh = [p for p in paths if p.exists()] if time.monotonic() - when < SELECTION_FRESH_S else []
        window.view.summon(category, fresh or None)
        window.present()
        dbg("wheel presented")

    def _on_selection(self, _action, param) -> None:
        """Files reports its selection (our Files extension); see WheelView.summon."""
        self._selection = (time.monotonic(), [Path(p) for p in param.unpack()])

    def _on_hide(self, _action, _param) -> None:
        from .window import GlassWindow

        for window in self.get_windows():
            if isinstance(window, GlassWindow) and window.mode == "drag" and not window.view.busy:
                window.close()

    # lifetime ------------------------------------------------------------------

    def _on_window_removed(self, _app, _window) -> None:
        if not self.get_windows() and not self._lingering:
            self._lingering = True
            self.hold()
            self._linger_id = GLib.timeout_add_seconds(LINGER_SECONDS, self._on_linger_timeout)

    def _on_linger_timeout(self) -> bool:
        self._linger_id = 0
        if self.queue.busy:
            return GLib.SOURCE_CONTINUE
        self._stop_linger()
        return GLib.SOURCE_REMOVE

    def _stop_linger(self) -> None:
        if self._linger_id:
            GLib.source_remove(self._linger_id)
            self._linger_id = 0
        if self._lingering:
            self._lingering = False
            self.release()

    def _on_queue_finished(self, queue: JobQueue) -> None:
        if any(w.get_visible() for w in self.get_windows()):
            return
        outputs, failed = queue.outputs, queue.failed
        if failed:
            title, body = "Conversion failed", failed[0].error.splitlines()[-1] if failed[0].error else ""
        elif outputs:
            title = "Done"
            body = f"Saved {outputs[0].name}" if len(outputs) == 1 else f"Saved {len(outputs)} items"
        else:
            return
        note = Gio.Notification.new(title)
        note.set_body(body)
        self.send_notification("result", note)

    def own_clipboard(self, clipboard: Gdk.Clipboard, provider: Gdk.ContentProvider) -> None:
        """Wayland clipboards die with their owner, so stay alive until someone else copies."""
        clipboard.set_content(provider)
        if clipboard in self._clipboard_holds:
            return
        self.hold()

        def changed(cb):
            if not cb.is_local():
                cb.disconnect(self._clipboard_holds.pop(cb))
                self.release()

        self._clipboard_holds[clipboard] = clipboard.connect("changed", changed)


def run(argv: list[str]) -> int:
    service = "--gapplication-service" in argv
    argv = [a for a in argv if a != "--gapplication-service"]
    app = ToolwheelApp(service=service)
    if service:
        try:
            app.register(None)
        except GLib.Error:
            # A service can't become a remote instance: another Toolwheel already owns the name.
            print("Toolwheel is already running; it will handle drags. Quit it first to restart.")
            return 0
    return app.run(argv)
