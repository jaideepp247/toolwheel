"""File actions (Category.ACTION): in-process handlers that need GTK. They never consume
the job queue. A handler returns True when the window may close straight away, or
False when it will call ``ctx.done()`` itself (e.g. after a folder dialog)."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gi.repository import Gdk, Gio, GLib, Gtk

from ..core.naming import unique_path
from ..core.registry import ANY, Category, Operation


@dataclass
class ActionContext:
    window: Gtk.Window
    app: Gtk.Application
    paths: list[Path]
    done: Callable[[str | None], None]  # call with an error message, or None on success

    def files(self) -> list[Gio.File]:
        return [Gio.File.new_for_path(str(p)) for p in self.paths]


def _bytes_provider(mime: str, data: str) -> Gdk.ContentProvider:
    return Gdk.ContentProvider.new_for_bytes(mime, GLib.Bytes.new(data.encode()))


def copy_files(ctx: ActionContext) -> bool:
    uris = [f.get_uri() for f in ctx.files()]
    provider = Gdk.ContentProvider.new_union([
        _bytes_provider("x-special/gnome-copied-files", "copy\n" + "\n".join(uris)),
        _bytes_provider("text/uri-list", "\r\n".join(uris) + "\r\n"),
        _bytes_provider("text/plain;charset=utf-8", "\n".join(map(str, ctx.paths))),
    ])
    ctx.app.own_clipboard(ctx.window.get_display().get_clipboard(), provider)
    return True


def copy_paths(ctx: ActionContext) -> bool:
    text = "\n".join(map(str, ctx.paths))
    provider = Gdk.ContentProvider.new_union([
        _bytes_provider("text/plain;charset=utf-8", text),
        _bytes_provider("text/plain", text),
    ])
    ctx.app.own_clipboard(ctx.window.get_display().get_clipboard(), provider)
    return True


def show_in_files(ctx: ActionContext) -> bool:
    Gtk.FileLauncher.new(ctx.files()[0]).open_containing_folder(ctx.window, None, None)
    return True


def open_default(ctx: ActionContext) -> bool:
    for f in ctx.files():
        Gtk.FileLauncher.new(f).launch(ctx.window, None, None)
    return True


def open_with(ctx: ActionContext) -> bool:
    launcher = Gtk.FileLauncher.new(ctx.files()[0])
    launcher.set_always_ask(True)

    def finished(obj, res):
        try:
            obj.launch_finish(res)
        except GLib.Error:
            pass
        ctx.done(None)

    launcher.launch(ctx.window, None, finished)
    return False


TERMINALS = (
    ("xdg-terminal-exec", []),
    ("ptyxis", ["--new-window"]),
    ("gnome-terminal", []),
    ("kgx", []),
    ("konsole", []),
    ("xfce4-terminal", []),
    ("alacritty", []),
    ("kitty", []),
    ("x-terminal-emulator", []),
)


def open_terminal(ctx: ActionContext) -> bool:
    first = ctx.paths[0]
    folder = first if first.is_dir() else first.parent
    for exe, args in TERMINALS:
        found = shutil.which(exe)
        if not found:
            continue
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.NONE)
        launcher.set_cwd(str(folder))
        try:
            launcher.spawnv([found, *args])
            return True
        except GLib.Error:
            continue
    ctx.done("No terminal emulator found")
    return False


def _transfer(ctx: ActionContext, move: bool) -> bool:
    dialog = Gtk.FileDialog(title="Move to…" if move else "Copy to…", modal=True)

    def chosen(obj, res):
        try:
            folder = obj.select_folder_finish(res)
        except GLib.Error:
            ctx.done(None)  # cancelled
            return
        target = Path(folder.get_path())

        def work():
            error = None
            try:
                for src in ctx.paths:
                    dest = unique_path(target / src.name)
                    if move:
                        shutil.move(str(src), dest)
                    elif src.is_dir():
                        shutil.copytree(src, dest, symlinks=True)
                    else:
                        shutil.copy2(src, dest)
            except OSError as exc:
                error = str(exc)
            GLib.idle_add(lambda: ctx.done(error) or GLib.SOURCE_REMOVE)

        threading.Thread(target=work, daemon=True).start()

    dialog.select_folder(ctx.window, None, chosen)
    return False


def move_to(ctx: ActionContext) -> bool:
    return _transfer(ctx, move=True)


def copy_to(ctx: ActionContext) -> bool:
    return _transfer(ctx, move=False)


def trash(ctx: ActionContext) -> bool:
    try:
        for f in ctx.files():
            f.trash(None)
    except GLib.Error as exc:
        ctx.done(exc.message)
        return False
    return True


def _action(op_id: str, label: str, icon: str, run, keywords=()) -> Operation:
    return Operation(id=f"action.{op_id}", category=Category.ACTION, label=label,
                     inputs=frozenset({ANY}), run=run, icon=icon, keywords=keywords)


OPERATIONS = [
    _action("open", "Open", "document-open-symbolic", open_default),
    _action("open_with", "Open With…", "view-more-symbolic", open_with, ("app",)),
    _action("copy", "Copy", "edit-copy-symbolic", copy_files, ("clipboard",)),
    _action("copy_path", "Copy Path", "insert-link-symbolic", copy_paths, ("location",)),
    _action("show", "Show in Files", "folder-open-symbolic", show_in_files, ("reveal", "folder")),
    _action("move_to", "Move to…", "document-send-symbolic", move_to),
    _action("copy_to", "Copy to…", "document-save-as-symbolic", copy_to, ("duplicate",)),
    _action("terminal", "Terminal", "utilities-terminal-symbolic", open_terminal, ("shell", "console")),
    _action("trash", "Trash", "user-trash-symbolic", trash, ("delete",)),
]
