"""The radial wheel: a custom widget drawn entirely with GSK render nodes (GPU), with
cached geometry and text layouts so a redraw allocates almost nothing in Python."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from gi.repository import Adw, Gdk, GObject, Gsk, Gtk, Pango

from . import glass
from .glass import DARK, LIGHT, point, rect, rgba, stops, with_alpha

DROP, CHOOSE, RUNNING, DONE, ERROR = "drop", "choose", "running", "done", "error"


@dataclass
class WheelItem:
    label: str
    icon: str
    op: object | None = None  # core Operation
    children: list[WheelItem] = field(default_factory=list)

    @property
    def is_group(self) -> bool:
        return bool(self.children)


class Wheel(Gtk.Widget):
    __gtype_name__ = "ToolwheelWheel"
    __gsignals__ = {
        "activated": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "selection-changed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "center-clicked": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    SIZE = 460

    def __init__(self):
        super().__init__()
        self.set_size_request(self.SIZE, self.SIZE)
        self.set_halign(Gtk.Align.CENTER)
        self.items: list[WheelItem] = []
        self.selected = -1
        self.state = DROP
        self.progress = -1.0
        self.thumbnail: Gdk.Paintable | None = None
        self.center_icon = "folder-download-symbolic"
        self.drag_hover = False
        self.dark = True
        self._title = self._subtitle = None
        self._layouts: list[Pango.Layout] = []
        self._icons: list[Gtk.IconPaintable | None] = []
        self._hl: list[float] = []
        self._appear = 1.0
        self._spin = 0.0
        self._last_frame = 0
        self._tick_id = 0
        self._geom_key = None
        self._paths: list[Gsk.Path] = []
        self._animation = None
        style = Adw.StyleManager.get_default()
        style.connect("notify::accent-color", lambda *_: self.queue_draw())

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        self.add_controller(motion)
        click = Gtk.GestureClick()
        click.connect("pressed", self._on_pressed)
        self.add_controller(click)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self.add_controller(scroll)

    # public API ----------------------------------------------------------------

    def set_items(self, items: list[WheelItem], selected: int = 0, animate: bool = True) -> None:
        self.items = items
        self.selected = selected if items else -1
        self._hl = [1.0 if i == self.selected else 0.0 for i in range(len(items))]
        small = len(items) > 12
        font = Pango.FontDescription.from_string("Sans Bold 9" if small else "Sans Bold 10")
        self._layouts = []
        self._icons = []
        theme = Gtk.IconTheme.get_for_display(self.get_display())
        for item in items:
            layout = self.create_pango_layout(item.label + (" ›" if item.is_group else ""))
            layout.set_font_description(font)
            layout.set_alignment(Pango.Alignment.CENTER)
            self._layouts.append(layout)
            self._icons.append(
                theme.lookup_icon(item.icon, ["text-x-generic-symbolic"], 24, self.get_scale_factor(),
                                  Gtk.TextDirection.NONE, 0)
            )
        self._geom_key = None
        if animate:
            self.play_appear()
        self.queue_draw()

    def set_selected(self, index: int) -> None:
        if not self.items:
            return
        index %= len(self.items)
        if index != self.selected:
            self.selected = index
            self._ensure_tick()
            self.emit("selection-changed", index)

    def set_text(self, title: str, subtitle: str = "") -> None:
        self._title = self._make_layout(title, "Sans Bold 12", ellipsize=True)
        self._subtitle = self._make_layout(subtitle, "Sans 9.5", ellipsize=True) if subtitle else None
        self.queue_draw()

    def set_state(self, state: str) -> None:
        self.state = state
        if state == RUNNING:
            self._ensure_tick()
        self.queue_draw()

    def set_progress(self, value: float) -> None:
        self.progress = value
        if value < 0:
            self._ensure_tick()
        self.queue_draw()

    def set_thumbnail(self, paintable: Gdk.Paintable | None, icon: str | None = None) -> None:
        self.thumbnail = paintable
        if icon:
            self.center_icon = icon
        self.queue_draw()

    def set_dark(self, dark: bool) -> None:
        self.dark = dark
        self.queue_draw()

    def set_drag_hover(self, hover: bool) -> None:
        self.drag_hover = hover
        self.queue_draw()

    def play_appear(self) -> None:
        if self._animation:
            self._animation.skip()
        target = Adw.CallbackAnimationTarget.new(self._on_appear)
        self._animation = Adw.TimedAnimation.new(self, 0.0, 1.0, 320, target)
        self._animation.set_easing(Adw.Easing.EASE_OUT_BACK)
        self._animation.play()

    def hit(self, x: float, y: float) -> tuple[str | None, int]:
        cx, cy, r_out, r_in, r_c = self._geometry()
        dx, dy = x - cx, y - cy
        r = math.hypot(dx, dy)
        if r <= r_c:
            return "center", -1
        if r_in - 4 <= r <= r_out + 6 and self.items:
            n = len(self.items)
            per = 2 * math.pi / n
            angle = (math.atan2(dy, dx) + math.pi / 2) % (2 * math.pi)
            return "segment", int((angle + per / 2) // per) % n
        return None, -1

    # input -----------------------------------------------------------------------

    def _on_motion(self, _ctrl, x, y) -> None:
        if self.state != CHOOSE:
            return
        kind, index = self.hit(x, y)
        if kind == "segment":
            self.set_selected(index)

    def _on_pressed(self, gesture, _n, x, y) -> None:
        kind, index = self.hit(x, y)
        if kind is None:
            return  # let the window treat it as a click outside
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if kind == "center":
            self.emit("center-clicked")
        elif self.state == CHOOSE:
            self.set_selected(index)
            self.emit("activated", index)

    def _on_scroll(self, _ctrl, _dx, dy) -> bool:
        if self.state == CHOOSE and self.items and dy:
            self.set_selected(self.selected + (1 if dy > 0 else -1))
        return True

    # animation -------------------------------------------------------------------

    def _on_appear(self, value: float) -> None:
        self._appear = value
        self.queue_draw()

    def _ensure_tick(self) -> None:
        if not self._tick_id:
            self._last_frame = 0
            self._tick_id = self.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, clock) -> bool:
        now = clock.get_frame_time()
        dt = (now - self._last_frame) / 1e6 if self._last_frame else 1 / 60
        self._last_frame = now
        k = min(1.0, dt * 16)
        settled = True
        for i, value in enumerate(self._hl):
            target = 1.0 if i == self.selected else 0.0
            value += (target - value) * k
            if abs(target - value) < 0.01:
                value = target
            else:
                settled = False
            self._hl[i] = value
        spinning = self.state == RUNNING and self.progress < 0
        if spinning:
            self._spin = (self._spin + dt * 5.0) % (2 * math.pi)
        self.queue_draw()
        if settled and not spinning:
            self._tick_id = 0
            return False
        return True

    # drawing ---------------------------------------------------------------------

    def _make_layout(self, text: str, font: str, ellipsize: bool = False) -> Pango.Layout:
        layout = self.create_pango_layout(text)
        layout.set_font_description(Pango.FontDescription.from_string(font))
        layout.set_alignment(Pango.Alignment.CENTER)
        if ellipsize:
            layout.set_width(int(self.SIZE * 0.36 * Pango.SCALE))
            layout.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        return layout

    def _geometry(self):
        w, h = self.get_width(), self.get_height()
        size = min(w, h)
        r_out = size / 2 - 28
        r_in = r_out * 0.52
        return w / 2, h / 2, r_out, r_in, r_in - 12

    def _segment_paths(self, cx, cy, r_out, r_in):
        key = (cx, cy, r_out, len(self.items))
        if key != self._geom_key:
            n = max(1, len(self.items))
            per = 2 * math.pi / n
            pad = 3.0 / ((r_in + r_out) / 2)
            self._paths = [
                glass.sector_path(cx, cy, r_in, r_out, -math.pi / 2 + i * per - per / 2 + pad,
                                  -math.pi / 2 + i * per + per / 2 - pad)
                if n > 1 else glass.ring_path(cx, cy, r_in, r_out)
                for i in range(n)
            ]
            self._geom_key = key
        return self._paths

    def _accent(self) -> Gdk.RGBA:
        style = Adw.StyleManager.get_default()
        try:
            return style.get_accent_color_rgba()
        except AttributeError:
            return rgba(0.21, 0.52, 0.89)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        pal = DARK if self.dark else LIGHT
        accent = self._accent()
        cx, cy, r_out, r_in, r_c = self._geometry()
        if r_c <= 8:  # not allocated yet; negative radii make invalid regions
            return
        bounds = rect(cx - r_out, cy - r_out, 2 * r_out, 2 * r_out)

        t = self._appear
        snapshot.save()
        snapshot.translate(point(cx, cy))
        scale = 0.9 + 0.1 * t
        snapshot.scale(scale, scale)
        snapshot.rotate((1 - t) * -14)
        snapshot.translate(point(-cx, -cy))
        snapshot.push_opacity(max(0.0, min(1.0, t * 1.4)))

        # soft drop shadow, plus an accent glow while a drag hovers
        snapshot.append_outset_shadow(glass.circle_rrect(cx, cy, r_out), pal.shadow, 0, 16, 0, 44)
        if self.drag_hover:
            snapshot.append_outset_shadow(glass.circle_rrect(cx, cy, r_out), with_alpha(accent, 0.7), 0, 0, 2, 26)

        self._draw_ring(snapshot, pal, accent, cx, cy, r_out, r_in, bounds)
        self._draw_center(snapshot, pal, accent, cx, cy, r_c)

        snapshot.pop()
        snapshot.restore()

    def _draw_ring(self, snapshot, pal, accent, cx, cy, r_out, r_in, bounds) -> None:
        idle = self.state == DROP or not self.items
        dim = self.state in (RUNNING, DONE, ERROR)
        if idle:
            paths = [glass.sector_path(cx, cy, r_in, r_out, -math.pi / 2 + i * math.pi / 4 + 0.012,
                                       -math.pi / 2 + (i + 1) * math.pi / 4 - 0.012) for i in range(8)]
        else:
            paths = self._segment_paths(cx, cy, r_out, r_in)
        glass_stops = stops((0.0, pal.glass_top), (1.0, pal.glass_bottom))
        rim_stops = stops((0.0, pal.rim_top), (0.55, with_alpha(pal.rim_top, pal.rim_top.alpha * 0.35)),
                          (1.0, pal.rim_bottom))
        light_from, light_to = point(cx - r_out, cy - r_out), point(cx + r_out * 0.6, cy + r_out)
        rim_from, rim_to = point(cx, cy - r_out), point(cx, cy + r_out)
        thin = glass.stroke(1.0)
        n = max(1, len(self.items))
        per = 2 * math.pi / n
        r_mid = (r_in + r_out) / 2

        if dim:
            snapshot.push_opacity(0.45)
        for i, path in enumerate(paths):
            hl = 0.0 if idle or i >= len(self._hl) else self._hl[i]
            snapshot.push_fill(path, Gsk.FillRule.EVEN_ODD)
            snapshot.append_color(pal.tint, bounds)
            snapshot.append_linear_gradient(bounds, light_from, light_to, glass_stops)
            if self.drag_hover and idle:
                snapshot.append_color(with_alpha(accent, 0.18), bounds)
            if hl > 0.01:
                angle = -math.pi / 2 + i * per
                mx, my = cx + r_mid * math.cos(angle), cy + r_mid * math.sin(angle)
                rad = r_out * 0.75
                snapshot.append_radial_gradient(
                    rect(mx - rad, my - rad, 2 * rad, 2 * rad), point(mx, my), rad, rad, 0.0, 1.0,
                    stops((0.0, with_alpha(accent, 0.78 * hl)), (1.0, with_alpha(accent, 0.30 * hl))),
                )
            snapshot.pop()
            snapshot.push_stroke(path, thin)
            snapshot.append_linear_gradient(bounds, rim_from, rim_to, rim_stops)
            snapshot.pop()
            if hl > 0.01:
                snapshot.append_stroke(path, glass.stroke(1.5), with_alpha(rgba(1, 1, 1), 0.55 * hl))

        # grain over the whole ring
        snapshot.push_fill(glass.ring_path(cx, cy, r_in, r_out), Gsk.FillRule.EVEN_ODD)
        snapshot.push_repeat(bounds, rect(0, 0, 96, 96))
        snapshot.append_texture(glass.noise_texture(), rect(0, 0, 96, 96))
        snapshot.pop()
        snapshot.pop()

        if not idle:
            self._draw_labels(snapshot, pal, cx, cy, r_mid, per)
        if dim:
            snapshot.pop()

    def _draw_labels(self, snapshot, pal, cx, cy, r_mid, per) -> None:
        icon_size = 20 if len(self.items) > 12 else 24
        white = rgba(1, 1, 1, 0.98)
        for i, layout in enumerate(self._layouts):
            angle = -math.pi / 2 + i * per
            x, y = cx + r_mid * math.cos(angle), cy + r_mid * math.sin(angle)
            hl = self._hl[i] if i < len(self._hl) else 0.0
            color = white if (hl > 0.5 or self.dark) else pal.text
            icon = self._icons[i]
            if icon is not None:
                snapshot.save()
                snapshot.translate(point(x - icon_size / 2, y - icon_size - 2))
                icon.snapshot_symbolic(snapshot, icon_size, icon_size, [color])
                snapshot.restore()
            lw, _lh = layout.get_pixel_size()
            snapshot.save()
            snapshot.translate(point(x - lw / 2, y + 3))
            snapshot.append_layout(layout, color)
            snapshot.restore()

    def _draw_center(self, snapshot, pal, accent, cx, cy, r_c) -> None:
        disc = glass.circle_path(cx, cy, r_c)
        box = rect(cx - r_c, cy - r_c, 2 * r_c, 2 * r_c)
        snapshot.append_outset_shadow(glass.circle_rrect(cx, cy, r_c), with_alpha(pal.shadow, 0.25), 0, 6, 0, 18)
        snapshot.push_fill(disc, Gsk.FillRule.WINDING)
        snapshot.append_color(with_alpha(pal.tint, min(1.0, pal.tint.alpha * 1.5)), box)
        snapshot.append_linear_gradient(box, point(cx - r_c, cy - r_c), point(cx + r_c * 0.5, cy + r_c),
                                        stops((0.0, pal.center_top), (1.0, pal.center_bottom)))
        snapshot.pop()
        snapshot.push_stroke(disc, glass.stroke(1.0))
        snapshot.append_linear_gradient(box, point(cx, cy - r_c), point(cx, cy + r_c),
                                        stops((0.0, pal.rim_top), (1.0, pal.rim_bottom)))
        snapshot.pop()

        # progress track / arc
        if self.state == RUNNING:
            r_arc = r_c - 7
            snapshot.append_stroke(glass.circle_path(cx, cy, r_arc), glass.stroke(4), pal.track)
            if self.progress >= 0:
                a0, a1 = -math.pi / 2, -math.pi / 2 + max(0.02, self.progress) * 2 * math.pi
            else:
                a0 = self._spin - math.pi / 2
                a1 = a0 + math.pi * 0.55
            snapshot.append_stroke(glass.arc_path(cx, cy, r_arc, a0, a1), glass.stroke(4, True), accent)

        # icon or thumbnail
        top = cy - 50
        if self.state in (DONE, ERROR):
            name = "object-select-symbolic" if self.state == DONE else "dialog-error-symbolic"
            color = pal.success if self.state == DONE else pal.error
            self._draw_icon(snapshot, name, cx - 22, top - 2, 44, color)
        elif self.thumbnail is not None:
            size = 64
            snapshot.save()
            rr = Gsk.RoundedRect()
            rr.init_from_rect(rect(cx - size / 2, top - 8, size, size), 12)
            snapshot.push_rounded_clip(rr)
            snapshot.translate(point(cx - size / 2, top - 8))
            self.thumbnail.snapshot(snapshot, size, size)
            snapshot.pop()
            snapshot.restore()
        else:
            self._draw_icon(snapshot, self.center_icon, cx - 22, top - 2, 44, pal.text)

        if self._title is not None:
            w, _h = self._title.get_pixel_size()
            width = self._title.get_width() / Pango.SCALE if self._title.get_width() > 0 else w
            snapshot.save()
            snapshot.translate(point(cx - width / 2, cy + 22))
            snapshot.append_layout(self._title, pal.text)
            snapshot.restore()
        if self._subtitle is not None:
            w, _h = self._subtitle.get_pixel_size()
            width = self._subtitle.get_width() / Pango.SCALE if self._subtitle.get_width() > 0 else w
            snapshot.save()
            snapshot.translate(point(cx - width / 2, cy + 44))
            snapshot.append_layout(self._subtitle, pal.text_dim)
            snapshot.restore()

    def _draw_icon(self, snapshot, name, x, y, size, color) -> None:
        theme = Gtk.IconTheme.get_for_display(self.get_display())
        icon = theme.lookup_icon(name, ["text-x-generic-symbolic"], int(size), self.get_scale_factor(),
                                 Gtk.TextDirection.NONE, 0)
        snapshot.save()
        snapshot.translate(point(x, y))
        icon.snapshot_symbolic(snapshot, size, size, [color])
        snapshot.restore()
