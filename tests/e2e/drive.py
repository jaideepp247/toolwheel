#!/usr/bin/env python3
"""Drive a real drag inside a headless GNOME Shell through Mutter's RemoteDesktop API:
press on the drag source, move, tap a modifier, move onto a wheel segment, release."""

import math
import sys
import time

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

BTN_LEFT = 0x110
KEYSYMS = {"convert": 0xFFE1, "tool": 0xFFE3, "action": 0xFFE9}  # Shift_L, Control_L, Alt_L

bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(path, iface, method, sig=None, args=None, name="org.gnome.Mutter.RemoteDesktop"):
    return bus.call_sync(name, path, iface, method, GLib.Variant(sig, args) if sig else None,
                         None, Gio.DBusCallFlags.NONE, 5000, None)


def stamp(msg):
    print(time.strftime("%H:%M:%S.") + f"{time.time() % 1:.3f}"[2:], msg, flush=True)


def main():
    ring, seg_index, seg_count, wheel_size = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    session = call("/org/gnome/Mutter/RemoteDesktop", "org.gnome.Mutter.RemoteDesktop", "CreateSession").unpack()[0]
    s_iface = "org.gnome.Mutter.RemoteDesktop.Session"
    call(session, s_iface, "Start")

    def move(dx, dy, steps=1, pause=0.01):
        for _ in range(steps):
            call(session, s_iface, "NotifyPointerMotionRelative", "(dd)", (dx / steps, dy / steps))
            time.sleep(pause)

    def button(down):
        call(session, s_iface, "NotifyPointerButton", "(ib)", (BTN_LEFT, down))

    def key(keysym, down):
        call(session, s_iface, "NotifyKeyboardKeysym", "(ub)", (keysym, down))

    move(-5000, -5000)            # clamp to the top-left corner
    move(640, 400, steps=4)       # centre of the 1280x800 virtual monitor
    time.sleep(0.3)
    button(True)
    move(24, 18, steps=8, pause=0.03)   # past the drag threshold: the drag starts
    time.sleep(0.6)
    key(KEYSYMS[ring], True)
    time.sleep(0.12)
    key(KEYSYMS[ring], False)
    stamp(f"tapped {ring}")
    time.sleep(float(sys.argv[5]) if len(sys.argv) > 5 else 2.5)  # app wakes, wheel appears

    # The wheel is centred on the pointer. Move onto the target segment's middle radius.
    r_out = wheel_size / 2 - 28
    r_in = r_out * 0.52
    r_mid = (r_in + r_out) / 2
    angle = -math.pi / 2 + seg_index * 2 * math.pi / seg_count
    stamp("moving to segment")
    move(r_mid * math.cos(angle), r_mid * math.sin(angle), steps=12, pause=0.04)
    time.sleep(0.6)
    button(False)
    stamp("dropped")
    time.sleep(0.5)
    call(session, s_iface, "Stop")


main()
