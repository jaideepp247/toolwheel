"""Frosted-glass painting helpers for GSK snapshots: geometry paths, palettes, noise.

GNOME does not blur what is behind a window, so the glass is suggested with layered
translucent gradients, a bright top rim, soft shadows and a faint grain texture."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from functools import lru_cache

from gi.repository import Gdk, GLib, Graphene, Gsk


def rgba(r: float, g: float, b: float, a: float = 1.0) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


def with_alpha(color: Gdk.RGBA, alpha: float) -> Gdk.RGBA:
    return rgba(color.red, color.green, color.blue, alpha)


def stops(*pairs: tuple[float, Gdk.RGBA]) -> list[Gsk.ColorStop]:
    result = []
    for offset, color in pairs:
        stop = Gsk.ColorStop()
        stop.offset = offset
        stop.color = color
        result.append(stop)
    return result


def point(x: float, y: float) -> Graphene.Point:
    p = Graphene.Point()
    return p.init(x, y)


def rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    r = Graphene.Rect()
    return r.init(x, y, w, h)


def circle_rrect(cx: float, cy: float, r: float) -> Gsk.RoundedRect:
    rr = Gsk.RoundedRect()
    return rr.init_from_rect(rect(cx - r, cy - r, 2 * r, 2 * r), r)


def circle_path(cx: float, cy: float, r: float) -> Gsk.Path:
    b = Gsk.PathBuilder.new()
    b.add_circle(point(cx, cy), r)
    return b.to_path()


def ring_path(cx: float, cy: float, r_in: float, r_out: float) -> Gsk.Path:
    """Two circles; fill with ``Gsk.FillRule.EVEN_ODD`` to get a ring."""
    b = Gsk.PathBuilder.new()
    b.add_circle(point(cx, cy), r_out)
    b.add_circle(point(cx, cy), r_in)
    return b.to_path()


def sector_path(cx: float, cy: float, r_in: float, r_out: float, a0: float, a1: float) -> Gsk.Path:
    """Annular sector from angle a0 to a1 (radians, clockwise on screen)."""
    large = (a1 - a0) > math.pi
    b = Gsk.PathBuilder.new()
    b.move_to(cx + r_out * math.cos(a0), cy + r_out * math.sin(a0))
    b.svg_arc_to(r_out, r_out, 0, large, True, cx + r_out * math.cos(a1), cy + r_out * math.sin(a1))
    b.line_to(cx + r_in * math.cos(a1), cy + r_in * math.sin(a1))
    b.svg_arc_to(r_in, r_in, 0, large, False, cx + r_in * math.cos(a0), cy + r_in * math.sin(a0))
    b.close()
    return b.to_path()


def arc_path(cx: float, cy: float, r: float, a0: float, a1: float) -> Gsk.Path:
    b = Gsk.PathBuilder.new()
    if a1 - a0 >= 2 * math.pi - 1e-3:
        b.add_circle(point(cx, cy), r)
        return b.to_path()
    b.move_to(cx + r * math.cos(a0), cy + r * math.sin(a0))
    b.svg_arc_to(r, r, 0, (a1 - a0) > math.pi, True, cx + r * math.cos(a1), cy + r * math.sin(a1))
    return b.to_path()


def stroke(width: float, round_caps: bool = False) -> Gsk.Stroke:
    s = Gsk.Stroke.new(width)
    if round_caps:
        s.set_line_cap(Gsk.LineCap.ROUND)
    return s


@lru_cache(maxsize=1)
def noise_texture(size: int = 96, strength: int = 14) -> Gdk.Texture:
    """Premultiplied white grain with random alpha, tiled over glass surfaces."""
    raw = os.urandom(size * size)
    data = bytearray(size * size * 4)
    for i, v in enumerate(raw):
        a = v * strength // 255
        data[4 * i : 4 * i + 4] = bytes((a, a, a, a))
    return Gdk.MemoryTexture.new(
        size, size, Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED, GLib.Bytes.new(bytes(data)), size * 4
    )


@dataclass(frozen=True)
class Palette:
    tint: Gdk.RGBA  # smoke layer under the glass, keeps text legible on busy wallpapers
    glass_top: Gdk.RGBA
    glass_bottom: Gdk.RGBA
    center_top: Gdk.RGBA
    center_bottom: Gdk.RGBA
    rim_top: Gdk.RGBA
    rim_bottom: Gdk.RGBA
    text: Gdk.RGBA
    text_dim: Gdk.RGBA
    shadow: Gdk.RGBA
    track: Gdk.RGBA
    error: Gdk.RGBA
    success: Gdk.RGBA


DARK = Palette(
    tint=rgba(0.05, 0.05, 0.08, 0.40),
    glass_top=rgba(1, 1, 1, 0.20),
    glass_bottom=rgba(1, 1, 1, 0.06),
    center_top=rgba(1, 1, 1, 0.26),
    center_bottom=rgba(1, 1, 1, 0.10),
    rim_top=rgba(1, 1, 1, 0.55),
    rim_bottom=rgba(1, 1, 1, 0.08),
    text=rgba(1, 1, 1, 0.96),
    text_dim=rgba(1, 1, 1, 0.66),
    shadow=rgba(0, 0, 0, 0.38),
    track=rgba(1, 1, 1, 0.14),
    error=rgba(1.0, 0.42, 0.42),
    success=rgba(0.42, 0.88, 0.58),
)

LIGHT = Palette(
    tint=rgba(0.97, 0.97, 0.99, 0.30),
    glass_top=rgba(1, 1, 1, 0.72),
    glass_bottom=rgba(1, 1, 1, 0.42),
    center_top=rgba(1, 1, 1, 0.86),
    center_bottom=rgba(1, 1, 1, 0.58),
    rim_top=rgba(1, 1, 1, 0.95),
    rim_bottom=rgba(0, 0, 0, 0.10),
    text=rgba(0.08, 0.08, 0.11, 0.94),
    text_dim=rgba(0.08, 0.08, 0.11, 0.60),
    shadow=rgba(0, 0, 0, 0.20),
    track=rgba(0, 0, 0, 0.10),
    error=rgba(0.80, 0.14, 0.16),
    success=rgba(0.10, 0.58, 0.30),
)
