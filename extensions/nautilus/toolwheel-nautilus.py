"""Files (Nautilus) right-click item: "Convert with Toolwheel…".

Install to ~/.local/share/nautilus-python/extensions/ (needs the python3-nautilus
package), then restart Files with `nautilus -q`."""

import shutil
import subprocess

from gi.repository import Gio, GLib, GObject, Nautilus

APP_ID = "io.github.jaideepp247.Toolwheel"
OBJECT_PATH = "/io/github/jaideepp247/Toolwheel"


def _tell_selection(paths):
    """Let a running Toolwheel know what is selected, so a drag-and-tap can fill the
    wheel before the drag reaches it. Never starts Toolwheel, never blocks Files."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return
    bus.call(APP_ID, OBJECT_PATH, "org.gtk.Actions", "Activate",
             GLib.Variant("(sava{sv})", ("selection", [GLib.Variant("as", paths)], {})),
             None, Gio.DBusCallFlags.NO_AUTO_START, 500, None, lambda *_: None)


def _launch(paths):
    exe = shutil.which("toolwheel")
    if exe:
        cmd = [exe, *paths]
    elif shutil.which("flatpak"):
        cmd = ["flatpak", "run", APP_ID, *paths]
    else:
        return
    subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class ToolwheelMenuProvider(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        paths = []
        for f in files:
            location = f.get_location()
            path = location.get_path() if location else None
            if path:
                paths.append(path)
        if not paths:
            return []
        _tell_selection(paths)
        item = Nautilus.MenuItem(name="Toolwheel::open", label="Convert with Toolwheel…", icon=APP_ID)
        item.connect("activate", lambda *_: _launch(paths))
        return [item]
