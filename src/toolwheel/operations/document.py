"""Office documents through LibreOffice (headless), markup through pandoc.

LibreOffice locks its profile, so its jobs share an ``exclusive`` key and run one at a
time with a private profile that never touches the user's own LibreOffice settings."""

from __future__ import annotations

from ..core.config import cache_home
from ..core.registry import Category, Context, Operation

WRITER_IN = frozenset({"doc", "docx", "odt", "rtf", "txt", "html", "wpd", "pages", "dot", "dotx", "fodt"})
CALC_IN = frozenset({"xls", "xlsx", "ods", "csv", "tsv", "numbers", "fods"})
IMPRESS_IN = frozenset({"ppt", "pptx", "odp", "key", "pps", "ppsx", "fodp"})
PANDOC_IN = frozenset({"md", "rst", "org", "textile", "docx", "odt", "html", "epub", "ipynb", "tex"})

LO_FILTERS = {"txt": "txt:Text (encoded):UTF8"}


def _soffice(ext: str):
    def build(ctx: Context):
        profile = (cache_home() / "lo-profile").as_uri()
        return [[*ctx.tool("soffice"), f"-env:UserInstallation={profile}", "--headless",
                 "--norestore", "--nologo", "--convert-to", LO_FILTERS.get(ext, ext),
                 "--outdir", str(ctx.workdir), ctx.src]]
    return build


def _lo(app: str, inputs: frozenset[str], ext: str, label: str, icon: str) -> Operation:
    return Operation(
        id=f"office.{app}_to_{ext}", category=Category.CONVERT, label=label, group="Document",
        inputs=inputs, needs=("soffice",), build=_soffice(ext), output_ext=ext, icon=icon,
        exclusive="soffice",
    )


def _pandoc(ext: str, label: str, inputs: frozenset[str], args: list[str], icon: str) -> Operation:
    def build(ctx: Context):
        return [[*ctx.tool("pandoc"), ctx.src, *args, "-o", ctx.out(ext)]]

    return Operation(
        id=f"pandoc.to_{ext}", category=Category.CONVERT, label=label, group="Document",
        inputs=inputs, needs=("pandoc",), build=build, output_ext=ext, icon=icon, priority=1,
    )


DOC = "x-office-document-symbolic"
SHEET = "x-office-spreadsheet-symbolic"
SLIDES = "x-office-presentation-symbolic"
PDF_ICON = "x-office-document-symbolic"

OPERATIONS = [
    _lo("writer", WRITER_IN, "pdf", "PDF", PDF_ICON),
    _lo("writer", WRITER_IN, "docx", "DOCX", DOC),
    _lo("writer", WRITER_IN, "odt", "ODT", DOC),
    _lo("writer", WRITER_IN, "rtf", "RTF", DOC),
    _lo("writer", WRITER_IN, "txt", "Text", "text-x-generic-symbolic"),
    _lo("writer", WRITER_IN, "html", "HTML", "text-html-symbolic"),
    _lo("writer", WRITER_IN, "epub", "EPUB", "accessories-dictionary-symbolic"),
    _lo("calc", CALC_IN, "pdf", "PDF", PDF_ICON),
    _lo("calc", CALC_IN, "xlsx", "XLSX", SHEET),
    _lo("calc", CALC_IN, "ods", "ODS", SHEET),
    _lo("calc", CALC_IN, "csv", "CSV", SHEET),
    _lo("calc", CALC_IN, "html", "HTML", "text-html-symbolic"),
    _lo("impress", IMPRESS_IN, "pdf", "PDF", PDF_ICON),
    _lo("impress", IMPRESS_IN, "pptx", "PPTX", SLIDES),
    _lo("impress", IMPRESS_IN, "odp", "ODP", SLIDES),
    # pandoc: markup in and out; loses to LibreOffice where both can do the job
    _pandoc("html", "HTML", PANDOC_IN, ["--standalone", "--embed-resources"], "text-html-symbolic"),
    _pandoc("docx", "DOCX", PANDOC_IN, [], DOC),
    _pandoc("odt", "ODT", PANDOC_IN, [], DOC),
    _pandoc("epub", "EPUB", PANDOC_IN, [], "accessories-dictionary-symbolic"),
    _pandoc("md", "Markdown", PANDOC_IN | WRITER_IN - {"doc", "wpd", "pages", "dot", "dotx", "fodt"},
            ["-t", "gfm"], "text-x-generic-symbolic"),
    _pandoc("txt", "Text", PANDOC_IN, ["-t", "plain"], "text-x-generic-symbolic"),
]
