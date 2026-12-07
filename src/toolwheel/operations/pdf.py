"""PDF conversions through poppler-utils."""

from __future__ import annotations

from ..core.registry import Category, Context, Operation

PDF = frozenset({"pdf"})


def _pdftoppm(fmt: str, extra: list[str]):
    def build(ctx: Context):
        return [[*ctx.tool("pdftoppm"), f"-{fmt}", "-r", str(ctx.options.pdf_dpi), *extra,
                 ctx.src, str(ctx.workdir / ctx.stem)]]
    return build


OPERATIONS = [
    Operation(
        id="pdf.to_png", category=Category.CONVERT, label="PNG", group="Image", inputs=PDF,
        needs=("pdftoppm",), build=_pdftoppm("png", []), output_ext="png",
        icon="image-x-generic-symbolic", keywords=("pages", "images"),
    ),
    Operation(
        id="pdf.to_jpg", category=Category.CONVERT, label="JPG", group="Image", inputs=PDF,
        needs=("pdftoppm",), build=_pdftoppm("jpeg", ["-jpegopt", "quality=90"]),
        output_ext="jpg", icon="image-x-generic-symbolic", keywords=("jpeg", "pages"),
    ),
    Operation(
        id="pdf.to_txt", category=Category.CONVERT, label="Text", group="Document", inputs=PDF,
        needs=("pdftotext",), output_ext="txt", icon="text-x-generic-symbolic",
        build=lambda ctx: [[*ctx.tool("pdftotext"), "-layout", ctx.src, ctx.out("txt")]],
        keywords=("txt",),
    ),
    Operation(
        id="pdf.to_html", category=Category.CONVERT, label="HTML", group="Document", inputs=PDF,
        needs=("pdftotext",), output_ext="html", icon="text-html-symbolic",
        build=lambda ctx: [[*ctx.tool("pdftotext"), "-htmlmeta", "-layout", ctx.src, ctx.out("html")]],
    ),
]
