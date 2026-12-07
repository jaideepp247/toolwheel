# ruff: noqa: I001  (toolwheel.ui must be imported first: it pins the GI versions)
"""WheelView logic driven through its keyboard API. Widgets are created but never shown.
Skipped where no display is available (e.g. plain CI runners)."""

from __future__ import annotations

import os

import pytest

if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
    pytest.skip("needs a display", allow_module_level=True)

import toolwheel.ui  # noqa: F401
from gi.repository import Adw, Gdk

from toolwheel.core.config import Options
from toolwheel.core.jobs import JobQueue
from toolwheel.core.registry import Category
from toolwheel.operations import load_registry
from toolwheel.ui.view import MAX_RING, WheelView, build_items
from toolwheel.ui.wheel import CHOOSE, DROP

from .conftest import StubCaps

NONE = Gdk.ModifierType(0)


class FakeApp:
    def __init__(self):
        self.caps = StubCaps()
        self.registry = load_registry(extra=("toolwheel.ui.actions",))
        self.options = Options()
        self.queue = JobQueue()


@pytest.fixture(scope="module", autouse=True)
def adw():
    Adw.init()


@pytest.fixture
def view(tmp_path):
    v = WheelView(FakeApp(), "dropzone")
    return v


def touch(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"x")
    return p


def test_starts_in_drop_state(view):
    assert view.wheel.state == DROP


def test_open_image_shows_convert_ring(view, tmp_path):
    view.open_files([touch(tmp_path, "a.png")])
    assert view.wheel.state == CHOOSE
    assert view.category is Category.CONVERT
    assert any(i.label == "WebP" for i in view.items)


def test_arrows_wrap_around(view, tmp_path):
    view.open_files([touch(tmp_path, "a.png")])
    n = len(view.items)
    view.key_pressed(Gdk.KEY_Left, NONE)
    assert view.wheel.selected == n - 1
    view.key_pressed(Gdk.KEY_Right, NONE)
    assert view.wheel.selected == 0


def test_modifier_tap_switches_ring(view, tmp_path):
    view.open_files([touch(tmp_path, "a.png")])
    view.key_pressed(Gdk.KEY_Control_L, NONE)
    view.key_released(Gdk.KEY_Control_L)
    assert view.category is Category.TOOL
    view.key_pressed(Gdk.KEY_Alt_L, NONE)
    view.key_released(Gdk.KEY_Alt_L)
    assert view.category is Category.ACTION
    # a modifier used as part of a shortcut is not a tap
    view.key_pressed(Gdk.KEY_Shift_L, NONE)
    view.key_pressed(Gdk.KEY_a, Gdk.ModifierType.SHIFT_MASK)
    view.key_released(Gdk.KEY_Shift_L)
    assert view.category is Category.ACTION


def test_type_to_search_and_backspace(view, tmp_path):
    view.open_files([touch(tmp_path, "a.png")])
    for ch in "we":
        view.key_pressed(Gdk.unicode_to_keyval(ord(ch)), NONE)
    assert [i.label for i in view.items] == ["WebP"]
    view.key_pressed(Gdk.KEY_BackSpace, NONE)
    view.key_pressed(Gdk.KEY_BackSpace, NONE)
    assert len(view.items) > 1


def test_groups_open_sub_rings_and_escape_goes_back(view, tmp_path):
    view.open_files([touch(tmp_path, "clip.mp4")])
    groups = [i for i, item in enumerate(view.items) if item.is_group]
    assert groups, "video convert ring should be grouped"
    view.wheel.set_selected(groups[0])
    view.key_pressed(Gdk.KEY_Return, NONE)
    assert all(not i.is_group for i in view.items)
    view.key_pressed(Gdk.KEY_Escape, NONE)
    assert any(i.is_group for i in view.items)


def test_build_items_flat_when_small(registry):
    ops = list(registry)[:5]
    assert len(build_items(ops)) == 5
    many = list(registry)
    assert len(build_items(many)) <= max(MAX_RING, len({o.group for o in many}))


# drag mode (Shell extension: drag a file, tap a modifier, drop on a segment) -------------

@pytest.fixture
def drag_view():
    v = WheelView(FakeApp(), "drag")
    v.ran = []
    v.closed = []
    v.run = lambda op: v.ran.append(op.id)
    v.connect("close", lambda *_: v.closed.append(True))
    return v


def segment_point(view, index):
    """A point in wheel coordinates on the given segment (wheel is unallocated: use SIZE)."""
    import math

    size = view.wheel.SIZE
    view.wheel.get_width = lambda: size
    view.wheel.get_height = lambda: size
    _cx, _cy, r_out, r_in, _rc = view.wheel._geometry()
    angle = -math.pi / 2 + index * 2 * math.pi / len(view.items)
    r = (r_in + r_out) / 2
    return size / 2 + r * math.cos(angle), size / 2 + r * math.sin(angle)


def test_summon_then_files_show_requested_ring(drag_view, tmp_path):
    drag_view.summon(Category.TOOL)
    drag_view.drag_files([touch(tmp_path, "a.png")])
    assert drag_view.category is Category.TOOL


def test_later_tap_switches_ring(drag_view, tmp_path):
    drag_view.summon(Category.CONVERT)
    drag_view.drag_files([touch(tmp_path, "a.png")])
    drag_view.summon(Category.ACTION)
    assert drag_view.category is Category.ACTION


def test_drop_runs_hovered_segment(drag_view, tmp_path):
    drag_view.summon(Category.CONVERT)
    drag_view.drag_files([touch(tmp_path, "a.png")])
    index = next(i for i, it in enumerate(drag_view.items) if it.label == "WebP")
    drag_view.drag_hover_at(*segment_point(drag_view, index))
    assert drag_view.wheel.selected == index
    assert drag_view.drag_drop() is True
    assert drag_view.ran == ["image.to_webp"]


def test_drop_on_centre_cancels(drag_view, tmp_path):
    drag_view.summon(Category.CONVERT)
    drag_view.drag_files([touch(tmp_path, "a.png")])
    size = drag_view.wheel.SIZE
    drag_view.wheel.get_width = lambda: size
    drag_view.wheel.get_height = lambda: size
    drag_view.drag_hover_at(size / 2, size / 2)
    assert drag_view.drag_drop() is False
    assert drag_view.ran == [] and drag_view.closed


def test_dropping_on_group_opens_it_instead_of_running(drag_view, tmp_path):
    drag_view.summon(Category.CONVERT)
    drag_view.drag_files([touch(tmp_path, "clip.mp4")])
    group = next(i for i, it in enumerate(drag_view.items) if it.is_group)
    drag_view.drag_hover_at(*segment_point(drag_view, group))
    assert drag_view.drag_drop() is False
    assert drag_view.ran == [] and all(not it.is_group for it in drag_view.items)


def test_selection_hint_fills_wheel_before_the_drag_arrives(drag_view, tmp_path):
    photo = touch(tmp_path, "a.png")
    drag_view.summon(Category.CONVERT, hint=[photo])
    assert drag_view.category is Category.CONVERT
    assert any(it.label == "WebP" for it in drag_view.items)
    # the real dragged file differs from the hint: it wins
    clip = touch(tmp_path, "clip.mp4")
    drag_view.drag_files([clip])
    assert drag_view.paths == [clip]
