#!/usr/bin/env python3
"""A maximised window that starts a file drag wherever you press. Stands in for Files
in the end-to-end test (its icon positions are unknown in a headless shell)."""

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

path = sys.argv[1]
app = Gtk.Application(application_id="io.github.jaideepp247.ToolwheelTestSource")


def activate(app):
    win = Gtk.ApplicationWindow(application=app, title="drag source")
    win.set_child(Gtk.Label(label=f"drag me: {path}"))
    uri = Gio.File.new_for_path(path).get_uri()
    source = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
    if os.environ.get("E2E_SOURCE") == "urilist":
        source.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_bytes(
            "text/uri-list", GLib.Bytes.new((uri + "\r\n").encode())))
    else:  # like Files: a GdkFileList value, which GTK also offers via the document portal
        files = Gdk.FileList.new_from_array([Gio.File.new_for_path(path)])
        value = GObject.Value(Gdk.FileList, files)
        source.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(value))
    source.connect("drag-end", lambda _s, _d, deleted: print(f"drag-end deleted={deleted}", flush=True))
    source.connect("drag-cancel", lambda _s, _d, reason: print(f"drag-cancel reason={reason.value_nick}", flush=True)
                   or False)
    win.add_controller(source)
    win.maximize()
    win.present()
    print("source ready", flush=True)


app.connect("activate", activate)
app.run([])
