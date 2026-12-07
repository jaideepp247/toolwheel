"""File-kind detection: normalised extensions, compound archive suffixes, magic bytes."""

from __future__ import annotations

from pathlib import Path

DIR = "dir"

ALIASES = {
    "jpeg": "jpg", "jpe": "jpg", "jfif": "jpg",
    "tif": "tiff",
    "htm": "html",
    "heif": "heic",
    "aif": "aiff",
    "oga": "ogg",
    "markdown": "md",
    "mpeg": "mpg",
    "tgz": "tar.gz", "txz": "tar.xz", "tbz2": "tar.bz2", "tbz": "tar.bz2",
}

COMPOUND = ("tar.gz", "tar.xz", "tar.bz2", "tar.zst")

# (offset, signature, kind). Used only when a file has no usable extension.
MAGIC = (
    (0, b"\x89PNG\r\n\x1a\n", "png"),
    (0, b"\xff\xd8\xff", "jpg"),
    (0, b"GIF8", "gif"),
    (0, b"%PDF", "pdf"),
    (0, b"PK\x03\x04", "zip"),
    (0, b"7z\xbc\xaf\x27\x1c", "7z"),
    (0, b"Rar!", "rar"),
    (0, b"\x1f\x8b", "gz"),
    (0, b"ID3", "mp3"),
    (0, b"fLaC", "flac"),
    (0, b"OggS", "ogg"),
    (4, b"ftyp", "mp4"),
    (8, b"WEBP", "webp"),
    (8, b"WAVE", "wav"),
    (8, b"AVI ", "avi"),
    (0, b"\x1aE\xdf\xa3", "mkv"),
)


def normalize_ext(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    return ALIASES.get(ext, ext)


def split_name(name: str) -> tuple[str, str]:
    """Split ``archive.tar.gz`` into ``("archive", "tar.gz")``, keeping compound suffixes."""
    lower = name.lower()
    for comp in COMPOUND:
        if lower.endswith("." + comp) and len(name) > len(comp) + 1:
            return name[: -len(comp) - 1], comp
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        return name, ""
    return stem, ext


def sniff(path: Path) -> str:
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError:
        return ""
    for offset, sig, kind in MAGIC:
        if head[offset : offset + len(sig)] == sig:
            return kind
    return ""


def kind_of(path: Path) -> str:
    """Normalised kind for *path*: an extension like ``jpg``, ``tar.gz``, or ``dir``."""
    if path.is_dir():
        return DIR
    _, ext = split_name(path.name)
    return normalize_ext(ext) if ext else sniff(path)


def stem_of(path: Path) -> str:
    return path.name if path.is_dir() else split_name(path.name)[0]
