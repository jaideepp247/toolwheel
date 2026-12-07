"""Headless command line: list and run operations without a display.

    toolwheel --list FILE...          operations available for FILE(s)
    toolwheel --run OP_ID FILE...     run one operation, print the result paths
    toolwheel --caps                  installed backends and what is missing
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .core.capabilities import APT_PACKAGES, TOOLS, Capabilities
from .core.config import Options
from .core.registry import Category
from .operations import load_registry

HEADLESS_FLAGS = ("--list", "--run", "--caps", "--version", "-h", "--help")


def wants_headless(argv: list[str]) -> bool:
    return any(a in HEADLESS_FLAGS or a.startswith("--run=") for a in argv)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="toolwheel", description="Drop a file, pick a format.")
    parser.add_argument("files", nargs="*", type=Path, help="files to open in the wheel")
    parser.add_argument("--list", action="store_true", help="list operations for FILES")
    parser.add_argument("--run", metavar="OP_ID", help="run an operation on FILES")
    parser.add_argument("--out", metavar="DIR", help="output folder for --run")
    parser.add_argument("--caps", action="store_true", help="show installed backends")
    parser.add_argument("--version", action="version", version=f"toolwheel {__version__}")
    args = parser.parse_args(argv)

    caps = Capabilities()
    registry = load_registry()

    if args.caps:
        for name in TOOLS:
            mark = "✓" if caps.has(name) else "·"
            print(f" {mark} {name:<14} {' '.join(caps.tool(name)) if caps.has(name) else ''}")
        locked = registry.locked(caps)
        if locked:
            pkgs = sorted({APT_PACKAGES.get(n, n) for n in locked})
            if os.environ.get("SNAP") or os.path.exists("/.flatpak-info"):
                print(f"\n{sum(locked.values())} operations need {', '.join(sorted(locked))}, "
                      "which this package doesn't include.")
            else:
                print(f"\n{sum(locked.values())} operations need: sudo apt install {' '.join(pkgs)}")
        print(f"\n{len(registry)} operations registered.")
        return 0

    files = [f.resolve() for f in args.files]
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        print(f"toolwheel: no such file: {', '.join(missing)}", file=sys.stderr)
        return 2

    if args.list:
        found = registry.for_files(files, caps)
        for cat in Category:
            if cat is Category.ACTION or not found[cat]:
                continue
            print(f"{cat.value}:")
            for op in found[cat]:
                print(f"  {op.id:<26} {op.group + ' · ' if op.group else ''}{op.label}")
        return 0

    if args.run:
        return _run(args.run, files, args.out, caps, registry)

    parser.print_help()
    return 0


def _run(op_id: str, files: list[Path], out: str | None, caps, registry) -> int:
    from gi.repository import GLib

    from .core.jobs import JobQueue

    try:
        op = registry.get(op_id)
    except KeyError:
        print(f"toolwheel: unknown operation {op_id!r}", file=sys.stderr)
        return 2
    if not files:
        print("toolwheel: --run needs at least one file", file=sys.stderr)
        return 2
    if not op.is_available(caps):
        print(f"toolwheel: {op_id} needs {', '.join(caps.missing(op.needs)) or 'a missing backend'}",
              file=sys.stderr)
        return 3
    from .core.formats import kind_of

    if not op.accepts([kind_of(f) for f in files], caps):
        print(f"toolwheel: {op_id} does not accept these files", file=sys.stderr)
        return 2
    if op.build is None and op.func is None:
        print(f"toolwheel: {op_id} only works in the app", file=sys.stderr)
        return 2

    options = Options.load()
    if out:
        options.output_dir = str(Path(out).expanduser().resolve())
    loop = GLib.MainLoop()
    queue = JobQueue()
    queue.connect("finished", lambda *_: loop.quit())
    queue.submit(op, files, caps, options)
    loop.run()
    for path in queue.outputs:
        print(path)
    for job in queue.failed:
        print(f"toolwheel: {job.inputs[0].name}: {job.error}", file=sys.stderr)
    return 1 if queue.failed else 0
