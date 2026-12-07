"""Archives. zip/tar run in-process (stdlib, worker thread); 7z/rar need the 7z binary."""

from __future__ import annotations

import os
import tarfile
import zipfile
from pathlib import Path

from ..core.registry import ANY, Category, Context, Operation

TAR_MODES = {"tar.gz": "w:gz", "tar.xz": "w:xz", "tar.bz2": "w:bz2"}
EXTRACTABLE = frozenset({"zip", "tar", "tar.gz", "tar.xz", "tar.bz2", "7z", "rar", "cbz", "cbr"})


def _archive_name(ctx: Context, ext: str) -> Path:
    stem = ctx.stem if len(ctx.inputs) == 1 else (ctx.inputs[0].parent.name or "Archive")
    return ctx.workdir / f"{stem}.{ext}"


def _walk(root: Path):
    """Yield (absolute path, name inside the archive) for a file or folder."""
    if root.is_file():
        yield root, root.name
        return
    yield root, root.name
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(dirnames) + sorted(filenames):
            full = Path(dirpath) / name
            yield full, str(full.relative_to(root.parent))


def make_zip(ctx: Context) -> None:
    with zipfile.ZipFile(_archive_name(ctx, "zip"), "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in ctx.inputs:
            for full, arcname in _walk(item):
                zf.write(full, arcname)


def make_tar(ext: str):
    def run(ctx: Context) -> None:
        with tarfile.open(_archive_name(ctx, ext), TAR_MODES[ext]) as tf:
            for item in ctx.inputs:
                tf.add(item, arcname=item.name)
    return run


def _safe_target(root: Path, name: str) -> Path:
    target = (root / name).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"Refusing to extract {name!r} outside the target folder")
    return target


def extract(ctx: Context) -> None:
    src, kind = ctx.inputs[0], ctx.kind
    if kind in ("zip", "cbz"):
        with zipfile.ZipFile(src) as zf:
            for member in zf.infolist():
                _safe_target(ctx.workdir, member.filename)
            zf.extractall(ctx.workdir)
    else:
        with tarfile.open(src) as tf:
            tf.extractall(ctx.workdir, filter="data")  # rejects absolute paths, links out, devices


def _7z_extract(ctx: Context):
    return [[*ctx.tool("7z"), "x", "-y", f"-o{ctx.workdir}", ctx.src]]


def _7z_create(ctx: Context):
    return [[*ctx.tool("7z"), "a", "-y", str(_archive_name(ctx, "7z")), *map(str, ctx.inputs)]]


ARCHIVE_ICON = "package-x-generic-symbolic"

OPERATIONS = [
    Operation(
        id="archive.zip", category=Category.CONVERT, label="ZIP", group="Archive", inputs=frozenset({ANY}),
        func=make_zip, output_ext="zip", icon=ARCHIVE_ICON, multi=True, keywords=("compress",),
    ),
    *[
        Operation(
            id=f"archive.{ext.replace('.', '_')}", category=Category.CONVERT, label=ext.upper(),
            group="Archive", inputs=frozenset({ANY}), func=make_tar(ext), output_ext=ext,
            icon=ARCHIVE_ICON, multi=True,
        )
        for ext in TAR_MODES
    ],
    Operation(
        id="archive.7z", category=Category.CONVERT, label="7Z", group="Archive", inputs=frozenset({ANY}),
        needs=("7z",), build=_7z_create, output_ext="7z", icon=ARCHIVE_ICON, multi=True,
    ),
    Operation(
        id="archive.extract", category=Category.TOOL, label="Extract",
        inputs=frozenset({"zip", "cbz", "tar", "tar.gz", "tar.xz", "tar.bz2"}),
        func=extract, icon="folder-open-symbolic", collect="folder", keywords=("unzip",),
    ),
    Operation(
        id="archive.extract_7z", category=Category.TOOL, label="Extract",
        inputs=frozenset({"7z", "rar", "cbr"}), needs=("7z",), build=_7z_extract,
        icon="folder-open-symbolic", collect="folder", keywords=("unrar",),
    ),
]
