"""E-books through Calibre's ``ebook-convert``."""

from __future__ import annotations

from ..core.registry import Category, Operation

EBOOK_IN = frozenset({"epub", "mobi", "azw3", "azw", "fb2", "lit", "pdb", "cbz", "cbr"})

TARGETS = [("epub", "EPUB"), ("azw3", "AZW3"), ("mobi", "MOBI"), ("pdf", "PDF"),
           ("docx", "DOCX"), ("fb2", "FB2"), ("txt", "Text")]

OPERATIONS = [
    Operation(
        id=f"ebook.to_{ext}", category=Category.CONVERT, label=label, group="E-book",
        inputs=EBOOK_IN, needs=("ebook-convert",), output_ext=ext,
        icon="accessories-dictionary-symbolic",
        build=lambda ctx, ext=ext: [[*ctx.tool("ebook-convert"), ctx.src, ctx.out(ext)]],
        keywords=("kindle",) if ext in ("azw3", "mobi") else (),
    )
    for ext, label in TARGETS
]
