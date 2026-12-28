"""Image conversions through ImageMagick."""

from __future__ import annotations

import sys

from ..core import svg
from ..core.registry import Category, Context, Operation

IMAGE_IN = frozenset({
    "png", "jpg", "webp", "gif", "bmp", "tiff", "heic", "avif", "ico", "svg", "jxl",
    "psd", "tga", "ppm", "pgm", "pbm", "pnm", "jp2", "qoi", "xcf", "dng",
})

# Inputs that may hold several frames/pages; take the first when the target can't.
MULTI_FRAME = {"gif", "ico", "tiff", "webp", "psd", "xcf"}
MULTI_FRAME_TARGETS = {"gif", "tiff", "webp", "pdf"}


def magick_input(ctx: Context, target: str | None = None) -> list[str]:
    """Input arguments: first frame when needed, EXIF orientation."""
    src = ctx.src
    if ctx.kind in MULTI_FRAME and (target or ctx.kind) not in MULTI_FRAME_TARGETS:
        src += "[0]"
    return [src, "-auto-orient"]


def _readable(kind: str, caps) -> bool:
    return kind == "svg" or caps.magick_reads(kind)


def _target(ext: str, label: str, extra, keywords=()) -> Operation:
    def build(ctx: Context):
        q = str(ctx.options.image_quality)
        args = [a.replace("{q}", q) for a in extra]
        if ctx.kind == "svg":  # dot-file: an intermediate, not a result
            png = str(ctx.workdir / ".rendered.png")
            return [[sys.executable, svg.__file__, ctx.src, png],
                    [*ctx.tool("magick"), png, *args, ctx.out(ext)]]
        return [[*ctx.tool("magick"), *magick_input(ctx, ext), *args, ctx.out(ext)]]

    return Operation(
        id=f"image.to_{ext}",
        category=Category.CONVERT,
        label=label,
        group="Image",
        inputs=IMAGE_IN,
        needs=("magick",),
        build=build,
        output_ext=ext,
        icon="image-x-generic-symbolic",
        keywords=keywords,
        input_filter=_readable,
        available=lambda caps, ext=ext: caps.magick_writes(ext),
    )


OPERATIONS = [
    _target("png", "PNG", []),
    _target("jpg", "JPG", ["-background", "white", "-alpha", "remove", "-quality", "{q}"], ("jpeg",)),
    _target("webp", "WebP", ["-quality", "{q}"]),
    _target("avif", "AVIF", ["-quality", "{q}"]),
    _target("heic", "HEIC", ["-quality", "{q}"]),
    _target("jxl", "JPEG XL", ["-quality", "{q}"]),
    _target("gif", "GIF", []),
    _target("tiff", "TIFF", ["-compress", "lzw"]),
    _target("bmp", "BMP", ["-background", "white", "-alpha", "remove"]),
    _target("ico", "ICO", ["-background", "none", "-resize", "256x256>",
                           "-define", "icon:auto-resize=256,128,64,48,32,16"], ("icon", "favicon")),
    _target("pdf", "PDF", []),
]
