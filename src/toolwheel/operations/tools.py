"""File tools: compress, resize, rotate, merge, split, strip metadata…"""

from __future__ import annotations

from ..core.registry import Category, Context, Operation
from .image import IMAGE_IN, magick_input
from .media import AUDIO_IN, VIDEO_IN, ffmpeg

PDF = frozenset({"pdf"})
RASTER = IMAGE_IN - {"svg", "xcf", "psd", "dng"}


def _magick_tool(op_id, label, args, icon, suffix, keywords=()) -> Operation:
    def build(ctx: Context):
        extra = list(args(ctx)) if callable(args) else list(args)
        return [[*ctx.tool("magick"), *magick_input(ctx), *extra, ctx.out()]]

    return Operation(
        id=op_id, category=Category.TOOL, label=label, group="Image", inputs=RASTER,
        needs=("magick",), build=build, suffix=suffix, icon=icon, keywords=keywords,
        input_filter=lambda kind, caps: caps.magick_reads(kind) and caps.magick_writes(kind),
    )


def _compress_image_args(ctx: Context) -> list[str]:
    if ctx.kind == "png":
        return ["-strip", "-define", "png:compression-level=9", "-define", "png:compression-filter=5"]
    return ["-strip", "-quality", str(min(ctx.options.image_quality, 75))]


def _ffmpeg_tool(op_id, label, group, inputs, args, icon, suffix, out_ext=None, keywords=(),
                 pre=None) -> Operation:
    def build(ctx: Context):
        return [ffmpeg(ctx, list(args), ctx.out(out_ext), pre=pre)]

    return Operation(
        id=op_id, category=Category.TOOL, label=label, group=group, inputs=inputs,
        needs=("ffmpeg",), build=build, output_ext=out_ext, suffix=suffix, icon=icon,
        progress="ffmpeg", keywords=keywords,
    )


def _gs_pdf(extra: list[str]):
    def build(ctx: Context):
        return [[*ctx.tool("gs"), "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6", "-dNOPAUSE",
                 "-dQUIET", "-dBATCH", "-dSAFER", *extra, f"-sOutputFile={ctx.out('pdf')}", ctx.src]]
    return build


def _merge_pdfs(ctx: Context):
    return [[*ctx.tool("pdfunite"), *map(str, ctx.inputs), ctx.out("pdf")]]


def _split_pdf(ctx: Context):
    return [[*ctx.tool("pdfseparate"), ctx.src, str(ctx.workdir / f"{ctx.stem} page %d.pdf")]]


def _images_to_pdf(ctx: Context):
    return [[*ctx.tool("magick"), *map(str, ctx.inputs), "-auto-orient", ctx.out("pdf")]]


IMG = "image-x-generic-symbolic"
VID = "video-x-generic-symbolic"
AUD = "audio-x-generic-symbolic"
PDF_ICON = "x-office-document-symbolic"

OPERATIONS = [
    # images
    _magick_tool("image.compress", "Compress", _compress_image_args, "package-x-generic-symbolic",
                 "compressed", ("smaller", "optimize")),
    _magick_tool("image.resize_half", "Resize 50%", ["-resize", "50%"], "zoom-out-symbolic", "50%",
                 ("scale", "smaller")),
    _magick_tool("image.resize_1920", "Fit 1920px", ["-resize", "1920x1920>"], "zoom-fit-best-symbolic",
                 "1920px", ("resize", "hd")),
    _magick_tool("image.rotate_cw", "Rotate Right", ["-rotate", "90"], "object-rotate-right-symbolic",
                 "rotated"),
    _magick_tool("image.rotate_ccw", "Rotate Left", ["-rotate", "-90"], "object-rotate-left-symbolic",
                 "rotated"),
    _magick_tool("image.flip", "Flip", ["-flop"], "object-flip-horizontal-symbolic", "flipped",
                 ("mirror",)),
    _magick_tool("image.grayscale", "Grayscale", ["-colorspace", "Gray"], "color-select-symbolic",
                 "grayscale", ("black and white",)),
    _magick_tool("image.strip", "Strip Metadata", ["-strip"], "security-high-symbolic", "clean",
                 ("exif", "privacy", "gps")),
    Operation(
        id="image.combine_pdf", category=Category.TOOL, label="Combine to PDF", group="Image",
        inputs=RASTER, needs=("magick",), build=_images_to_pdf, output_ext="pdf", suffix="combined",
        icon=PDF_ICON, multi=True, min_inputs=2, keywords=("merge",),
    ),
    # video
    _ffmpeg_tool("video.compress", "Compress", "Video", VIDEO_IN,
                 ["-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-preset", "medium", "-crf", "28",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"],
                 "package-x-generic-symbolic", "compressed", "mp4", ("smaller",)),
    _ffmpeg_tool("video.720p", "720p", "Video", VIDEO_IN,
                 ["-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"],
                 "zoom-out-symbolic", "720p", "mp4", ("resize",)),
    _ffmpeg_tool("video.mute", "Mute", "Video", VIDEO_IN, ["-an", "-c:v", "copy"],
                 "audio-volume-muted-symbolic", "muted", keywords=("remove audio",)),
    _ffmpeg_tool("video.rotate", "Rotate Right", "Video", VIDEO_IN,
                 ["-vf", "transpose=1", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy"],
                 "object-rotate-right-symbolic", "rotated"),
    _ffmpeg_tool("video.thumbnail", "Snapshot", "Video", VIDEO_IN, ["-frames:v", "1", "-update", "1"],
                 IMG, "frame", "png", ("thumbnail", "frame"), pre=["-ss", "1"]),
    _ffmpeg_tool("video.strip", "Strip Metadata", "Video", VIDEO_IN,
                 ["-map", "0", "-map_metadata", "-1", "-c", "copy"], "security-high-symbolic", "clean",
                 keywords=("privacy", "gps")),
    # audio
    _ffmpeg_tool("audio.compress", "Compress", "Audio", AUDIO_IN,
                 ["-vn", "-c:a", "libmp3lame", "-b:a", "128k"], "package-x-generic-symbolic", "compressed",
                 "mp3", ("smaller",)),
    _ffmpeg_tool("audio.normalize", "Normalize", "Audio", AUDIO_IN,
                 ["-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11"], "audio-volume-high-symbolic",
                 "normalized", keywords=("loudness", "volume")),
    # pdf
    Operation(
        id="pdf.compress", category=Category.TOOL, label="Compress", group="PDF", inputs=PDF,
        needs=("gs",), build=_gs_pdf(["-dPDFSETTINGS=/ebook", "-dDetectDuplicateImages=true"]),
        output_ext="pdf", suffix="compressed", icon="package-x-generic-symbolic", keywords=("smaller",),
    ),
    Operation(
        id="pdf.grayscale", category=Category.TOOL, label="Grayscale", group="PDF", inputs=PDF,
        needs=("gs",), build=_gs_pdf(["-sColorConversionStrategy=Gray", "-dProcessColorModel=/DeviceGray"]),
        output_ext="pdf", suffix="grayscale", icon="color-select-symbolic",
    ),
    Operation(
        id="pdf.merge", category=Category.TOOL, label="Merge", group="PDF", inputs=PDF,
        needs=("pdfunite",), build=_merge_pdfs, output_ext="pdf", suffix="merged",
        icon="view-dual-symbolic", multi=True, min_inputs=2, keywords=("combine", "join"),
    ),
    Operation(
        id="pdf.split", category=Category.TOOL, label="Split Pages", group="PDF", inputs=PDF,
        needs=("pdfseparate",), build=_split_pdf, output_ext="pdf", suffix="pages",
        icon="edit-cut-symbolic", collect="folder", keywords=("separate",),
    ),
]
