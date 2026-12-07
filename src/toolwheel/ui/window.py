"""Windows.

* ``overlay``: a full-screen translucent scrim with the wheel in the middle (files
  arrived via Open With / Files menu / CLI).
* ``dropzone``: a small borderless glass window you drag files onto (app launched
  without files).
* ``drag``: a borderless wheel the Shell extension places under the cursor mid-drag;
  drop the file onto a segment."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from .glass import point
from .view import WheelView

DRAG_TITLE = "Toolwheel Drag Wheel"  # the Shell extension finds the window by this title


class GlassWindow(Gtk.ApplicationWindow):
    __gtype_name__ = "ToolwheelWindow"

    def __init__(self, app, mode: str = "overlay"):
        super().__init__(application=app, title=DRAG_TITLE if mode == "drag" else "Toolwheel",
                         decorated=False)
        self.mode = mode
        self.add_css_class("toolwheel")
        self.add_css_class(mode)
        self.view = WheelView(app, mode)
        self.view.connect("close", lambda *_: self.close())

        if mode == "overlay":
            self.set_child(self.view)
            self.fullscreen()
            click = Gtk.GestureClick()
            click.connect("released", self._on_click_outside)
            self.add_controller(click)
        elif mode == "drag":
            self.set_default_size(560, 680)
            self.set_resizable(False)
            self.set_child(self.view)
        else:
            self.set_default_size(560, 620)
            self.set_resizable(False)
            self.set_child(Gtk.WindowHandle(child=self.view))

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, kv, _code, state: self.view.key_pressed(kv, state))
        keys.connect("key-released", lambda _c, kv, _code, _state: self.view.key_released(kv))
        self.add_controller(keys)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda *_: self.view.poke())
        self.add_controller(motion)

        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", lambda *_: self._sync_theme(style))
        self._sync_theme(style)

    def _sync_theme(self, style: Adw.StyleManager) -> None:
        if style.get_dark():
            self.remove_css_class("light")
        else:
            self.add_css_class("light")

    def _on_click_outside(self, _gesture, _n, x, y) -> None:
        picked = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        if picked is self or picked is self.view:
            self.close()
        elif picked is self.view.wheel:
            ok, local = self.compute_point(self.view.wheel, point(x, y))
            if ok and self.view.wheel.hit(local.x, local.y)[0] is None:
                self.close()
