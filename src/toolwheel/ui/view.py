"""WheelView: the wheel plus category pills and footer, and the state machine
drop → choose → running → done/error that drives them."""

from __future__ import annotations

import os
from collections import OrderedDict
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from ..core.jobs import State
from ..core.registry import Category, Operation
from . import thumbs
from .actions import ActionContext
from .glass import point
from .wheel import CHOOSE, DONE, DROP, ERROR, RUNNING, Wheel, WheelItem

MAX_RING = 12
ALWAYS_GROUPED = {"Archive"}  # offered for every file, so keep it to one segment
CATEGORY_NAMES = {Category.CONVERT: "Convert", Category.TOOL: "Tools", Category.ACTION: "Actions"}
CATEGORY_KEYS = {Category.CONVERT: "⇧", Category.TOOL: "Ctrl", Category.ACTION: "Alt"}
DEBUG_FLAG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "toolwheel" / "debug"
DEBUG = bool(os.environ.get("TOOLWHEEL_DEBUG"))


def debugging() -> bool:
    """TOOLWHEEL_DEBUG=1, or `touch ~/.config/toolwheel/debug` for the running copy."""
    return DEBUG or DEBUG_FLAG.exists()


def dbg(*args) -> None:
    if not debugging():
        return
    import time

    line = " ".join(str(a) for a in (f"{time.monotonic():.3f}", *args))
    if debugging():
        print(line, flush=True)
    else:
        try:
            with open(DEBUG_FLAG.parent / "debug.log", "a") as fh:
                fh.write(line + "\n")
        except OSError:
            pass


URI_LIST = "text/uri-list"
SPRING_MS = 600  # hover this long over a group (or the centre) while dragging to open (or go back)
MODIFIER_CATEGORY = {
    Gdk.KEY_Shift_L: Category.CONVERT, Gdk.KEY_Shift_R: Category.CONVERT,
    Gdk.KEY_Control_L: Category.TOOL, Gdk.KEY_Control_R: Category.TOOL,
    Gdk.KEY_Alt_L: Category.ACTION, Gdk.KEY_Alt_R: Category.ACTION,
    Gdk.KEY_Meta_L: Category.ACTION, Gdk.KEY_Meta_R: Category.ACTION,
}


def build_items(ops: list[Operation]) -> list[WheelItem]:
    """Flat ring when it fits. Otherwise groups stay flat in order (the first is the
    file's own family, e.g. Image for a PNG) while the ring still fits, and the rest
    collapse into one segment each that opens a sub-ring."""
    groups: OrderedDict[str, list[Operation]] = OrderedDict()
    for op in ops:
        groups.setdefault(op.group or "More", []).append(op)
    if len(groups) == 1:
        return [WheelItem(op.label, op.icon, op) for op in ops]
    flatten: set[str] = set()
    used = len(groups)  # every group costs at least one segment
    for name, members in groups.items():
        if name in ALWAYS_GROUPED:
            continue
        if used - 1 + len(members) <= MAX_RING:
            flatten.add(name)
            used += len(members) - 1
    items = []
    for name, members in groups.items():
        if name in flatten or len(members) == 1:
            items.extend(WheelItem(o.label, o.icon, o) for o in members)
        else:
            items.append(WheelItem(name, members[0].icon,
                                   children=[WheelItem(o.label, o.icon, o) for o in members]))
    return items


class WheelView(Gtk.Box):
    __gtype_name__ = "ToolwheelWheelView"
    __gsignals__ = {
        "close": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, app, mode: str = "overlay"):
        """mode: "overlay" (files given up front), "dropzone" (wait for a drop), or
        "drag" (summoned mid-drag by the Shell extension; drop onto a segment)."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.app = app
        self.mode = mode
        self.dropzone = mode == "dropzone"
        self.drag = mode == "drag"
        self._drag_ring: Category = Category.CONVERT
        self._hover: tuple[str | None, int] = (None, -1)
        self._spring = 0
        self._reading: Gdk.Drop | None = None
        self._after_read: list = []
        self.paths: list[Path] = []
        self.ops: dict[Category, list[Operation]] = {c: [] for c in Category}
        self.category: Category | None = None
        self.top_items: list[WheelItem] = []
        self.ring_stack: list[list[WheelItem]] = []
        self.filter = ""
        self._pending_mod = None
        self._auto_close = 0
        self._queue_handlers: list[int] = []

        self.wheel = Wheel()
        self.wheel.connect("activated", lambda _w, i: self.activate(i))
        self.wheel.connect("selection-changed", lambda *_: self._update_center())
        self.wheel.connect("center-clicked", self._on_center_clicked)
        self.append(self.wheel)

        self.tabs = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.tab_buttons: dict[Category, Gtk.ToggleButton] = {}
        group = None
        for cat in Category:
            box = Gtk.Box(spacing=8)
            box.append(Gtk.Label(label=CATEGORY_NAMES[cat]))
            key = Gtk.Label(label=CATEGORY_KEYS[cat])
            key.add_css_class("kbd")
            box.append(key)
            button = Gtk.ToggleButton(child=box, focusable=False)
            button.add_css_class("glass-pill")
            if group:
                button.set_group(group)
            group = group or button
            button.connect("toggled", self._on_tab_toggled, cat)
            self.tab_buttons[cat] = button
            self.tabs.append(button)
        self.append(self.tabs)

        self.footer = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hhomogeneous=False,
                                vhomogeneous=False, halign=Gtk.Align.CENTER)
        hint = Gtk.Label(label="←  →  choose     ⏎  apply     Esc  close     type to search")
        hint.add_css_class("hint")
        self.footer.add_named(hint, "hint")
        drop_hint = Gtk.Label(label="Drop files here  ·  Ctrl+O to browse  ·  Esc to close")
        drop_hint.add_css_class("hint")
        self.footer.add_named(drop_hint, "drop")
        drag_hint = Gtk.Label(label="Drop on a segment     tap  ⇧  Ctrl  Alt  to switch     middle cancels")
        drag_hint.add_css_class("hint")
        self.footer.add_named(drag_hint, "drag")
        cancel = self._pill("Cancel", "process-stop-symbolic", self._on_cancel)
        self.footer.add_named(cancel, "running")
        self.result_box = Gtk.Box(spacing=8)
        self.footer.add_named(self.result_box, "result")
        self.append(self.footer)

        if self.drag:
            # Read text/uri-list ourselves instead of GTK's GdkFileList loader: that one
            # may go through the document portal and silently never deliver in some
            # sessions. We need the files while hovering, before the drop.
            drop = Gtk.DropTargetAsync.new(Gdk.ContentFormats.new([URI_LIST]), Gdk.DragAction.COPY)
            drop.connect("accept", lambda _t, d: d.get_formats().contain_mime_type(URI_LIST))
            drop.connect("drag-enter", self._on_async_motion)
            drop.connect("drag-motion", self._on_async_motion)
            drop.connect("drag-leave", lambda *_: self._set_hover(None, -1))
            drop.connect("drop", self._on_async_drop)
        else:
            drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
            drop.connect("enter", self._on_drag_enter)
            drop.connect("leave", lambda *_: self.wheel.set_drag_hover(False))
            drop.connect("drop", self._on_drop)
        self.add_controller(drop)

        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", lambda *_: self.wheel.set_dark(style.get_dark()))
        self.wheel.set_dark(style.get_dark())

        self.connect("destroy", lambda *_: self._disconnect_queue())
        self.show_drop()
        if self.drag:
            # The Shell centres the window on the pointer, so centre the wheel in it:
            # a spacer above mirrors the pills and hint below.
            self.remove(self.tabs)
            self.remove(self.footer)
            bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
            bottom.append(self.tabs)
            bottom.append(self.footer)
            self.append(bottom)
            top = Gtk.Box()
            self.prepend(top)
            sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
            sizes.add_widget(top)
            sizes.add_widget(bottom)
            self._sizes = sizes
            self.wheel.set_text("Toolwheel", "Bring the file here")
            self.footer.set_visible_child_name("drag")

    # states ------------------------------------------------------------------

    def show_drop(self) -> None:
        self.paths = []
        self.category = None
        self.wheel.set_items([], animate=False)
        self.wheel.set_state(DROP)
        self.wheel.set_thumbnail(None, "folder-download-symbolic")
        self.wheel.set_text("Drop files here", "Toolwheel")
        self.tabs.set_visible(False)
        self.footer.set_visible_child_name("drop")

    def open_files(self, paths: list[Path]) -> None:
        self._cancel_auto_close()
        self.paths = [p for p in paths if p.exists()]
        if not self.paths:
            self._show_message(ERROR, "File not found", "Toolwheel works with local files")
            return
        self.ops = self.app.registry.for_files(self.paths, self.app.caps)
        first = self.paths[0]
        self.wheel.set_thumbnail(None, thumbs.symbolic_icon_for(first))
        if len(self.paths) == 1:
            thumbs.load_async(first, 64, self._on_thumbnail)
        for cat, button in self.tab_buttons.items():
            button.set_sensitive(bool(self.ops[cat]))
        start = next((c for c in Category if self.ops[c]), None)
        if start is None:
            self._show_message(ERROR, "Nothing to do", "No converter handles this file type yet")
            return
        self.tabs.set_visible(True)
        self.show_category(start)

    def show_category(self, cat: Category) -> None:
        if not self.ops.get(cat):
            return
        self.category = cat
        self.ring_stack = []
        self.filter = ""
        self.top_items = build_items(self.ops[cat])
        self.wheel.set_state(CHOOSE)
        self.wheel.set_items(self.top_items)
        button = self.tab_buttons[cat]
        if not button.get_active():
            button.set_active(True)
        self.footer.set_visible_child_name("drag" if self.drag else "hint")
        self._update_center()

    def _show_message(self, state: str, title: str, subtitle: str = "") -> None:
        self.wheel.set_state(state)
        self.wheel.set_text(title, subtitle)
        self.tabs.set_visible(False)
        self._set_result_buttons(state)
        self.footer.set_visible_child_name("result")

    # choosing --------------------------------------------------------------------

    @property
    def items(self) -> list[WheelItem]:
        return self.wheel.items

    def activate(self, index: int) -> None:
        if self.wheel.state != CHOOSE or not (0 <= index < len(self.items)):
            return
        item = self.items[index]
        if item.is_group:
            self.ring_stack.append(self.items)
            self.wheel.set_items(item.children)
            self._update_center()
        elif item.op is not None:
            self.run(item.op)

    def back(self) -> bool:
        if self.filter:
            self.filter = ""
            self.wheel.set_items(self.top_items, animate=False)
            self._update_center()
            return True
        if self.ring_stack:
            self.wheel.set_items(self.ring_stack.pop())
            self._update_center()
            return True
        return False

    def _apply_filter(self) -> None:
        pool = self.ops.get(self.category, [])
        matches = [op for op in pool if op.matches(self.filter)] if self.filter else None
        if matches is None:
            self.wheel.set_items(self.top_items, animate=False)
        else:
            self.wheel.set_items([WheelItem(o.label, o.icon, o) for o in matches[:16]], animate=False)
        self.ring_stack = []
        self._update_center()

    def _update_center(self) -> None:
        if self.wheel.state != CHOOSE:
            return
        name = self.paths[0].name if len(self.paths) == 1 else f"{len(self.paths)} files"
        if self.filter:
            sub = f"Search: {self.filter}" + ("" if self.items else "  (no match)")
        elif 0 <= self.wheel.selected < len(self.items):
            item = self.items[self.wheel.selected]
            sub = f"{CATEGORY_NAMES[self.category]}  →  {item.label}"
        else:
            sub = CATEGORY_NAMES.get(self.category, "")
        self.wheel.set_text(name, sub)

    # running -----------------------------------------------------------------

    def run(self, op: Operation) -> None:
        if op.category is Category.ACTION:
            ctx = ActionContext(self.get_root(), self.app, list(self.paths), self._on_action_done)
            try:
                close_now = op.run(ctx)
            except Exception as exc:
                self._on_action_done(str(exc))
                return
            if close_now:
                self._finish_and_close()
            return
        queue = self.app.queue
        self._disconnect_queue()
        self._queue_handlers = [
            queue.connect("progress", lambda _q, v: self._on_progress(v)),
            queue.connect("finished", lambda _q: self._on_finished()),
        ]
        self.wheel.set_progress(-1)
        self.wheel.set_state(RUNNING)
        self.wheel.set_text(op.label, "Working…")
        self.tabs.set_visible(False)
        self.footer.set_visible_child_name("running")
        queue.submit(op, list(self.paths), self.app.caps, self.app.options)

    def _on_progress(self, value: float) -> None:
        self.wheel.set_progress(value)
        if value >= 0 and self.wheel.state == RUNNING:
            jobs = self.app.queue.jobs
            done = sum(1 for j in jobs if j.state is State.DONE)
            count = f"  ·  {done}/{len(jobs)}" if len(jobs) > 1 else ""
            self.wheel.set_text(f"{int(value * 100)}%", f"Working…{count}")

    def _on_finished(self) -> None:
        self._disconnect_queue()
        queue = self.app.queue
        failed, outputs = queue.failed, queue.outputs
        if failed:
            first = failed[0].error.splitlines()[-1] if failed[0].error else "Unknown error"
            title = "Failed" if not outputs else f"{len(failed)} of {len(queue.jobs)} failed"
            self._last_error = "\n\n".join(f"{j.inputs[0].name}:\n{j.error}" for j in failed)
            self._show_message(ERROR, title, first)
            return
        if not outputs:  # cancelled
            self.show_drop() if self.dropzone else self.emit("close")
            return
        self._outputs = outputs
        detail = f"Saved {outputs[0].name}" if len(outputs) == 1 else f"Saved {len(outputs)} items"
        self._show_message(DONE, "Done", detail)
        self._schedule_auto_close()

    def _on_cancel(self, *_):
        self.app.queue.cancel_all()

    def _on_action_done(self, error: str | None) -> None:
        if error:
            self._last_error = error
            self._show_message(ERROR, "Couldn’t do that", error.splitlines()[0])
        else:
            self._finish_and_close()

    def _finish_and_close(self) -> None:
        if self.dropzone:
            self.show_drop()
        else:
            self.emit("close")

    # footer buttons ----------------------------------------------------------------

    def _pill(self, label: str, icon: str, callback) -> Gtk.Button:
        box = Gtk.Box(spacing=8)
        box.append(Gtk.Image(icon_name=icon))
        box.append(Gtk.Label(label=label))
        button = Gtk.Button(child=box, focusable=False)
        button.add_css_class("glass-pill")
        button.connect("clicked", callback)
        return button

    def _set_result_buttons(self, state: str) -> None:
        while child := self.result_box.get_first_child():
            self.result_box.remove(child)
        if state == DONE:
            self.result_box.append(self._pill("Open", "document-open-symbolic", self._open_output))
            self.result_box.append(self._pill("Show in Files", "folder-open-symbolic", self._show_output))
        elif state == ERROR and getattr(self, "_last_error", ""):
            self.result_box.append(self._pill("Copy Error", "edit-copy-symbolic", self._copy_error))
        if self.paths and state in (DONE, ERROR):
            self.result_box.append(self._pill("Again", "view-refresh-symbolic", lambda *_: self.open_files(self.paths)))
        self.result_box.append(self._pill("Close", "window-close-symbolic", lambda *_: self._finish_and_close()))

    def _open_output(self, *_):
        from gi.repository import Gio

        Gtk.FileLauncher.new(Gio.File.new_for_path(str(self._outputs[0]))).launch(self.get_root(), None, None)
        self._finish_and_close()

    def _show_output(self, *_):
        from gi.repository import Gio

        Gtk.FileLauncher.new(Gio.File.new_for_path(str(self._outputs[0]))).open_containing_folder(
            self.get_root(), None, None)
        self._finish_and_close()

    def _copy_error(self, *_):
        self.get_display().get_clipboard().set(self._last_error)

    # auto close ---------------------------------------------------------------------

    def _schedule_auto_close(self) -> None:
        self._cancel_auto_close()
        if self.drag:
            self._auto_close = GLib.timeout_add(1500, self._on_auto_close)
            return
        seconds = self.app.options.auto_close_seconds
        if seconds > 0:
            self._auto_close = GLib.timeout_add_seconds(seconds, self._on_auto_close)

    def _cancel_auto_close(self) -> None:
        if self._auto_close:
            GLib.source_remove(self._auto_close)
            self._auto_close = 0

    def poke(self) -> None:
        """Pointer activity: postpone auto close while the user is looking."""
        if self._auto_close:
            self._schedule_auto_close()

    def _on_auto_close(self) -> bool:
        self._auto_close = 0
        self._finish_and_close()
        return GLib.SOURCE_REMOVE

    # input --------------------------------------------------------------------------

    def _on_tab_toggled(self, button: Gtk.ToggleButton, cat: Category) -> None:
        if button.get_active() and cat != self.category and self.wheel.state == CHOOSE:
            self.show_category(cat)

    def _on_center_clicked(self, *_):
        if self.wheel.state == CHOOSE:
            self.back()
        elif self.wheel.state == DROP:
            self.browse()

    def _on_drag_enter(self, *_):
        self.wheel.set_drag_hover(True)
        return Gdk.DragAction.COPY

    def _on_drop(self, _target, value, _x, _y) -> bool:
        self.wheel.set_drag_hover(False)
        if self.wheel.state == RUNNING:
            return False
        paths = [Path(f.get_path()) for f in value.get_files() if f.get_path()]
        if not paths:
            return False
        self.open_files(paths)
        return True

    def browse(self) -> None:
        dialog = Gtk.FileDialog(title="Choose files", modal=True)

        def chosen(obj, res):
            try:
                files = obj.open_multiple_finish(res)
            except GLib.Error:
                return
            self.open_files([Path(f.get_path()) for f in files if f.get_path()])

        dialog.open_multiple(self.get_root(), None, chosen)

    def _disconnect_queue(self) -> None:
        for handler in self._queue_handlers:
            self.app.queue.disconnect(handler)
        self._queue_handlers = []

    def key_pressed(self, keyval: int, state: Gdk.ModifierType) -> bool:
        self.poke()
        if keyval in MODIFIER_CATEGORY:
            self._pending_mod = keyval
            return False
        self._pending_mod = None
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        wheel_state = self.wheel.state

        if keyval == Gdk.KEY_Escape:
            if wheel_state == CHOOSE and self.back():
                return True
            self.emit("close")
            return True
        if ctrl and keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self.browse()
            return True
        if ctrl and keyval in (Gdk.KEY_q, Gdk.KEY_Q, Gdk.KEY_w, Gdk.KEY_W):
            self.emit("close")
            return True
        if wheel_state in (DONE, ERROR) and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._finish_and_close()
            return True
        if wheel_state != CHOOSE:
            return False

        if keyval in (Gdk.KEY_Right, Gdk.KEY_Down, Gdk.KEY_Tab):
            self.wheel.set_selected(self.wheel.selected + 1)
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab):
            self.wheel.set_selected(self.wheel.selected - 1)
        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.activate(self.wheel.selected)
        elif keyval == Gdk.KEY_BackSpace:
            if self.filter:
                self.filter = self.filter[:-1]
                self._apply_filter()
            else:
                self.back()
        elif not ctrl and Gdk.KEY_1 <= keyval <= Gdk.KEY_9 and not self.filter:
            index = keyval - Gdk.KEY_1
            if index < len(self.items):
                self.wheel.set_selected(index)
                self.activate(index)
        else:
            char = chr(Gdk.keyval_to_unicode(keyval)) if Gdk.keyval_to_unicode(keyval) else ""
            if char and char.isprintable() and not ctrl:
                self.filter += char.lower()
                self._apply_filter()
            else:
                return False
        return True

    def key_released(self, keyval: int) -> None:
        if keyval == self._pending_mod and self.wheel.state == CHOOSE:
            cat = MODIFIER_CATEGORY[keyval]
            if self.ops.get(cat):
                self.show_category(cat)
        self._pending_mod = None

    # drag mode ------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Running or showing a result: the Shell's "hide" must not close it."""
        return self.wheel.state in (RUNNING, DONE, ERROR)

    def summon(self, ring: Category, hint: list[Path] | None = None) -> None:
        """Called (again) by the Shell extension; a later tap switches the ring.
        ``hint``: the files selected in Files, used to fill the wheel at once; the
        real dragged files replace them as soon as the drag reaches the wheel."""
        if debugging():
            dbg("summon", ring)
        self._drag_ring = ring
        if self.paths and self.wheel.state == CHOOSE:
            if self.ops.get(ring):
                self.show_category(ring)
        elif self.wheel.state == DROP and hint:
            dbg("prefill from selection", [str(p) for p in hint])
            self.drag_files(hint)
        elif self.wheel.state == DROP:
            self.wheel.set_text("Toolwheel", f"{CATEGORY_NAMES[ring]}  ·  bring the file here")

    def _read_dragged(self, drop: Gdk.Drop, then=None) -> None:
        """Fetch the dragged files' URIs once per drag; ``then`` runs after they arrive."""
        if then is not None:
            self._after_read.append(then)
        if self._reading is drop:
            return
        self._reading = drop

        def spliced(out, res):
            try:
                out.splice_finish(res)
                text = out.steal_as_bytes().get_data().decode("utf-8", "replace")
            except GLib.Error as exc:
                if debugging():
                    dbg("uri read failed:", exc.message)
                text = ""
            paths = [Path(p) for p in (Gio.File.new_for_uri(u.strip()).get_path()
                                       for u in text.splitlines() if u.strip() and not u.startswith("#")) if p]
            if debugging():
                dbg("drag files", [str(p) for p in paths])
            if paths and paths != self.paths and not self.busy:
                self.drag_files(paths)
            callbacks, self._after_read = self._after_read, []
            for callback in callbacks:
                callback()

        def opened(d, res):
            dbg("uri stream opened")
            try:
                stream, _mime = d.read_finish(res)
            except GLib.Error as exc:
                if debugging():
                    dbg("uri open failed:", exc.message)
                callbacks, self._after_read = self._after_read, []
                for callback in callbacks:
                    callback()
                return
            out = Gio.MemoryOutputStream.new_resizable()
            out.splice_async(stream, Gio.OutputStreamSpliceFlags.CLOSE_SOURCE
                             | Gio.OutputStreamSpliceFlags.CLOSE_TARGET,
                             GLib.PRIORITY_DEFAULT, None, spliced)

        drop.read_async([URI_LIST], GLib.PRIORITY_DEFAULT, None, opened)

    def _on_async_motion(self, _target, drop: Gdk.Drop, x: float, y: float) -> Gdk.DragAction:
        if self._reading is not drop:
            dbg("drag reached the wheel; reading files")
            self._read_dragged(drop)
        return self._on_drag_motion(x, y)

    def _on_async_drop(self, _target, drop: Gdk.Drop, x: float, y: float) -> bool:
        if debugging():
            dbg("drop signal")
        self._on_drag_motion(x, y)

        def finish():
            ok = self.drag_drop()
            drop.finish(Gdk.DragAction.COPY if ok else Gdk.DragAction(0))

        if self.paths and self._reading is drop and not self._after_read:
            finish()
        else:  # files not read yet (very fast drop): read, then decide
            self._read_dragged(drop, then=finish)
        return True

    def drag_files(self, paths: list[Path]) -> None:
        self.open_files(paths)
        if self.wheel.state == CHOOSE:
            ring = self._drag_ring if self.ops.get(self._drag_ring) else self.category
            if ring is not None and ring != self.category:
                self.show_category(ring)

    def _on_drag_motion(self, x: float, y: float) -> Gdk.DragAction:
        ok, local = self.compute_point(self.wheel, point(x, y))
        if ok:
            self.drag_hover_at(local.x, local.y)
        return Gdk.DragAction.COPY

    def drag_hover_at(self, x: float, y: float) -> None:
        """Pointer position in wheel coordinates while a drag hovers over us."""
        if self.wheel.state != CHOOSE:
            return
        kind, index = self.wheel.hit(x, y)
        if debugging():
            dbg(f"hover {x:.0f},{y:.0f} -> {kind} {index}")
        self._set_hover(kind, index)

    def _set_hover(self, kind: str | None, index: int) -> None:
        if (kind, index) == self._hover:
            return
        self._hover = (kind, index)
        if self._spring:
            GLib.source_remove(self._spring)
            self._spring = 0
        if kind == "segment":
            self.wheel.set_selected(index)
            if self.items[index].is_group:
                self._spring = GLib.timeout_add(SPRING_MS, self._on_spring, index)
        elif kind == "center" and self.ring_stack:
            self._spring = GLib.timeout_add(SPRING_MS, self._on_spring, -1)

    def _on_spring(self, index: int) -> bool:
        self._spring = 0
        self._hover = (None, -1)
        if index < 0:
            self.back()
        else:
            self.activate(index)
        return GLib.SOURCE_REMOVE

    def drag_drop(self) -> bool:
        """Run the hovered segment. Dropping on the centre or outside cancels."""
        kind, index = self._hover
        if debugging():
            dbg("drop on", kind, index, self.wheel.state)
        self._set_hover(None, -1)
        if self.wheel.state != CHOOSE or kind != "segment" or not (0 <= index < len(self.items)):
            self.emit("close")
            return False
        item = self.items[index]
        if item.is_group:
            self.activate(index)  # dropped on a group before it sprang open: show it
            return False
        self.run(item.op)
        return True

    def _on_thumbnail(self, texture) -> None:
        if texture is not None and self.paths:
            self.wheel.set_thumbnail(texture)
