from __future__ import annotations

from pathlib import Path

import pytest

from toolwheel.core.capabilities import parse_magick_formats
from toolwheel.core.config import Options
from toolwheel.core.formats import kind_of, normalize_ext, split_name
from toolwheel.core.naming import output_name, unique_path
from toolwheel.core.progress import parse_ffmpeg_line
from toolwheel.core.registry import Category

from .conftest import StubCaps


def test_split_name_keeps_compound_suffixes():
    assert split_name("backup.tar.gz") == ("backup", "tar.gz")
    assert split_name("photo.JPG") == ("photo", "JPG")
    assert split_name(".bashrc") == (".bashrc", "")
    assert split_name("README") == ("README", "")


def test_normalize_ext_aliases():
    assert normalize_ext(".JPEG") == "jpg"
    assert normalize_ext("tif") == "tiff"
    assert normalize_ext("tgz") == "tar.gz"


def test_kind_of_sniffs_files_without_extension(tmp_path):
    f = tmp_path / "noext"
    f.write_bytes(b"%PDF-1.7\n")
    assert kind_of(f) == "pdf"
    assert kind_of(tmp_path) == "dir"


def test_output_name_and_unique_path(tmp_path):
    assert output_name("photo", "webp") == "photo.webp"
    assert output_name("photo", "jpg", "compressed") == "photo (compressed).jpg"
    target = tmp_path / "photo.webp"
    assert unique_path(target) == target
    target.touch()
    assert unique_path(target).name == "photo (1).webp"
    (tmp_path / "photo (1).webp").touch()
    assert unique_path(target).name == "photo (2).webp"
    (tmp_path / "a.tar.gz").touch()
    assert unique_path(tmp_path / "a.tar.gz").name == "a (1).tar.gz"


def test_parse_magick_formats():
    text = (
        "   Format  Mode  Description\n"
        "-----------------------------\n"
        "     HEIC  HEIC      r--   High Efficiency Image Format\n"
        "     PNG*  PNG       rw-   Portable Network Graphics\n"
        "     WEBP* WEBP      rw+   WebP Image Format\n"
    )
    read, write = parse_magick_formats(text)
    assert {"HEIC", "PNG", "WEBP"} <= read
    assert "HEIC" not in write and "PNG" in write


def test_ffmpeg_progress():
    assert parse_ffmpeg_line("out_time_us=5000000", 10.0) == 0.5
    assert parse_ffmpeg_line("progress=end", 10.0) == 1.0
    assert parse_ffmpeg_line("frame=12", 10.0) is None
    assert parse_ffmpeg_line("out_time_us=1", 0) is None


def test_options_roundtrip(tmp_path):
    path = tmp_path / "config.json"
    opts = Options(image_quality=70, output_dir="/tmp")
    opts.save(path)
    loaded = Options.load(path)
    assert loaded.image_quality == 70 and loaded.output_dir == "/tmp"
    path.write_text('{"image_quality": "bad", "unknown": 1}')
    assert Options.load(path).image_quality == Options().image_quality


def test_svg_render_size():
    from toolwheel.core.svg import target_size

    assert target_size(100, 50) == (200, 100)
    assert target_size(10000, 5000) == (8192, 4096)
    assert target_size(0, 0) == (1024, 1024)


def test_registry_ids_unique_and_complete(registry):
    for op in registry:
        assert op.id and op.label and op.inputs, op.id
        has_impl = op.build or op.func or op.run
        assert has_impl, f"{op.id} has no implementation"


def test_for_files_filters_by_kind(registry, stub_caps, tmp_path):
    png = tmp_path / "a.png"
    png.touch()
    found = registry.for_files([png], stub_caps)
    convert_ids = {op.id for op in found[Category.CONVERT]}
    assert "image.to_webp" in convert_ids
    assert "image.to_png" not in convert_ids  # never convert to the same format
    assert all(not op.id.startswith("video.") for op in found[Category.CONVERT])
    assert "image.compress" in {op.id for op in found[Category.TOOL]}


def test_for_files_hides_ops_with_missing_tools(registry, tmp_path):
    mp4 = tmp_path / "a.mp4"
    mp4.touch()
    caps = StubCaps(missing=("ffmpeg",))
    found = registry.for_files([mp4], caps)
    assert not any(op.id.startswith(("video.", "audio.")) for op in found[Category.CONVERT])
    assert registry.locked(caps).get("ffmpeg", 0) > 10


def test_for_files_prefers_lower_priority(registry, stub_caps, tmp_path):
    docx = tmp_path / "a.docx"
    docx.touch()
    pdfs = [op for op in registry.for_files([docx], stub_caps)[Category.CONVERT] if op.output_ext == "odt"]
    assert [op.id for op in pdfs] == ["office.writer_to_odt"]  # LibreOffice beats pandoc


def test_multi_input_ops_need_enough_files(registry, stub_caps, tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    a.touch()
    b.touch()
    one = {op.id for op in registry.for_files([a], stub_caps)[Category.TOOL]}
    two = {op.id for op in registry.for_files([a, b], stub_caps)[Category.TOOL]}
    assert "pdf.merge" not in one and "pdf.merge" in two


def test_folders_only_go_to_bundling_ops(registry, stub_caps, tmp_path):
    found = registry.for_files([tmp_path], stub_caps)
    assert {op.id for op in found[Category.CONVERT]} >= {"archive.zip"}
    assert not found[Category.TOOL]


def test_every_builder_produces_argv(registry, stub_caps, options, tmp_path):
    """Each command builder returns lists of strings and writes only inside the work dir."""
    from toolwheel.core.registry import Context

    work = tmp_path / "work"
    work.mkdir()
    for op in registry:
        if op.build is None:
            continue
        kind = next(iter(op.inputs - {"*"}), "bin")
        inputs = [tmp_path / f"in{i}.{kind}" for i in range(max(1, op.min_inputs))]
        ctx = Context(inputs, work, stub_caps, options)
        commands = op.build(ctx)
        assert commands, op.id
        for argv in commands:
            assert all(isinstance(a, str) for a in argv), (op.id, argv)
            assert argv[0].startswith("/usr/bin/"), (op.id, argv)
        joined = " ".join(" ".join(c) for c in commands)
        assert str(work) in joined, f"{op.id} must write into the work dir"


def test_paths_with_spaces_stay_single_arguments(registry, stub_caps, options, tmp_path):
    from toolwheel.core.registry import Context

    src = tmp_path / "my photo (1).png"
    ctx = Context([src], tmp_path, stub_caps, options)
    argv = registry.get("image.to_webp").build(ctx)[0]
    assert str(src) in argv
    assert any(a.endswith("my photo (1).webp") for a in argv)


def test_stub_paths_are_paths():
    assert isinstance(Path("x"), Path)


def test_svg_command_prefers_rsvg_convert(stub_caps):
    from toolwheel.core import svg

    assert svg.command(stub_caps, "a.svg", "a.png")[0] == "/usr/bin/rsvg-convert"
    fallback = svg.command(StubCaps(missing=("rsvg-convert",)), "a.svg", "a.png")
    assert fallback[1:] == [svg.__file__, "a.svg", "a.png"]


def test_missing_svg_support_says_what_to_install(monkeypatch, tmp_path):
    from gi.repository import GdkPixbuf

    from toolwheel.core import svg

    monkeypatch.setattr(GdkPixbuf.Pixbuf, "get_formats", lambda: [])
    with pytest.raises(SystemExit, match="librsvg2-bin"):
        svg.render(str(tmp_path / "a.svg"), str(tmp_path / "a.png"))
