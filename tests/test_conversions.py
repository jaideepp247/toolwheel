"""End-to-end conversions through the real job queue. Each test skips when its backend
is not installed, so the suite runs anywhere and covers more where more is installed."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest
from gi.repository import GLib

from toolwheel.core.jobs import JobQueue, State
from toolwheel.core.registry import Category


def run(registry, caps, options, op_id, paths):
    op = registry.get(op_id)
    if not op.is_available(caps):
        pytest.skip(f"{op_id}: missing {caps.missing(op.needs)}")
    loop = GLib.MainLoop()
    queue = JobQueue()
    queue.connect("finished", lambda *_: loop.quit())
    GLib.timeout_add_seconds(120, lambda: loop.quit() or False)
    queue.submit(op, paths, caps, options)
    loop.run()
    assert not queue.failed, queue.failed[0].error
    return queue.outputs


def magic(path, n=12) -> bytes:
    return path.read_bytes()[:n]


def require(samples, key):
    if key not in samples:
        pytest.skip(f"cannot generate a {key} sample here")
    return samples[key]


@pytest.mark.parametrize("op_id,sig", [
    ("image.to_jpg", b"\xff\xd8\xff"),
    ("image.to_webp", b"RIFF"),
    ("image.to_gif", b"GIF8"),
    ("image.to_pdf", b"%PDF"),
    ("image.to_ico", b"\x00\x00\x01\x00"),
])
def test_image_conversions(registry, real_caps, options, samples, op_id, sig):
    out = run(registry, real_caps, options, op_id, [require(samples, "png")])
    assert len(out) == 1 and magic(out[0]).startswith(sig)


def test_svg_keeps_gradients(registry, real_caps, options, tmp_path):
    """ImageMagick's own SVG reader can render gradients as black."""
    from gi.repository import GdkPixbuf

    src = tmp_path / "logo.svg"
    shutil.copy(Path(__file__).parent / "data" / "gradient.svg", src)
    out = run(registry, real_caps, options, "image.to_png", [src])
    assert [p.name for p in out] == ["logo.png"]
    pix = GdkPixbuf.Pixbuf.new_from_file(str(out[0]))
    assert (pix.get_width(), pix.get_height()) == (80, 40)
    data, stride, ch = pix.get_pixels(), pix.get_rowstride(), pix.get_n_channels()
    left, right = data[20 * stride:][:3], data[20 * stride + 79 * ch:][:3]
    assert left[0] > 200 and left[2] < 60, left
    assert right[2] > 200 and right[0] < 60, right


def test_never_overwrites(registry, real_caps, options, samples):
    png = require(samples, "png")
    first = run(registry, real_caps, options, "image.to_webp", [png])[0]
    second = run(registry, real_caps, options, "image.to_webp", [png])[0]
    assert first.name == "photo.webp" and second.name == "photo (1).webp"
    assert not list(png.parent.glob(".toolwheel-*")), "work dirs must be cleaned up"


def test_image_tool_keeps_format(registry, real_caps, options, samples):
    out = run(registry, real_caps, options, "image.rotate_cw", [require(samples, "png")])[0]
    assert out.name == "photo (rotated).png"


def test_pdf_merge_split_and_pages(registry, real_caps, options, samples):
    a, b = require(samples, "pdf"), require(samples, "pdf2")
    merged = run(registry, real_caps, options, "pdf.merge", [a, b])[0]
    assert merged.name == "doc (merged).pdf"
    pages = run(registry, real_caps, options, "pdf.split", [merged])[0]
    assert pages.is_dir() and len(list(pages.iterdir())) == 2
    images = run(registry, real_caps, options, "pdf.to_png", [merged])[0]
    assert images.is_dir() and all(p.suffix == ".png" for p in images.iterdir())


def test_zip_folder_and_extract(registry, real_caps, options, samples):
    folder = samples["folder"]
    archive = run(registry, real_caps, options, "archive.zip", [folder])[0]
    assert archive.name == "folder.zip"
    names = zipfile.ZipFile(archive).namelist()
    assert "folder/sub/b.txt" in names
    extracted = run(registry, real_caps, options, "archive.extract", [archive])[0]
    assert (extracted / "sub" / "b.txt").read_text() == "b"


def test_tar_roundtrip(registry, real_caps, options, samples):
    archive = run(registry, real_caps, options, "archive.tar_xz", [samples["txt"]])[0]
    assert archive.name == "notes.tar.xz"
    out = run(registry, real_caps, options, "archive.extract", [archive])[0]
    assert out.is_dir()


def test_zip_slip_is_rejected(registry, real_caps, options, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escaped.txt", "nope")
    op = registry.get("archive.extract")
    loop = GLib.MainLoop()
    queue = JobQueue()
    queue.connect("finished", lambda *_: loop.quit())
    queue.submit(op, [evil], real_caps, options)
    loop.run()
    assert queue.failed and "outside" in queue.failed[0].error
    assert not (tmp_path.parent / "escaped.txt").exists()


def test_failure_reports_error_and_cleans_up(registry, real_caps, options, tmp_path):
    bogus = tmp_path / "broken.png"
    bogus.write_bytes(b"not an image")
    op = registry.get("image.to_webp")
    if not op.is_available(real_caps):
        pytest.skip("no ImageMagick")
    loop = GLib.MainLoop()
    queue = JobQueue()
    queue.connect("finished", lambda *_: loop.quit())
    queue.submit(op, [bogus], real_caps, options)
    loop.run()
    assert queue.failed and queue.failed[0].error
    assert queue.failed[0].state is State.FAILED
    assert sorted(p.name for p in tmp_path.iterdir()) == ["broken.png"]


def test_video_to_gif_and_audio(registry, real_caps, options, samples):
    mp4 = require(samples, "mp4")
    gif = run(registry, real_caps, options, "video.to_gif", [mp4])[0]
    assert magic(gif).startswith(b"GIF8")
    mp3 = run(registry, real_caps, options, "audio.to_mp3", [mp4])[0]
    assert mp3.suffix == ".mp3" and mp3.stat().st_size > 0


@pytest.mark.slow
def test_libreoffice_text_to_pdf(registry, real_caps, options, samples):
    out = run(registry, real_caps, options, "office.writer_to_pdf", [samples["txt"]])[0]
    assert magic(out).startswith(b"%PDF")


def test_batch_runs_every_file(registry, real_caps, options, samples, tmp_path):
    png = require(samples, "png")
    copies = []
    for i in range(3):
        dst = tmp_path / f"copy{i}.png"
        shutil.copy(png, dst)
        copies.append(dst)
    out = run(registry, real_caps, options, "image.to_jpg", copies)
    assert sorted(p.name for p in out) == ["copy0.jpg", "copy1.jpg", "copy2.jpg"]


def test_actions_are_ui_only(registry):
    assert not any(op.category is Category.ACTION for op in registry)
