# Developing and packaging Toolwheel

For contributing guidelines and how to add a converter, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Run from the checkout

```bash
PYTHONPATH=src python3 -m toolwheel path/to/file.png   # the wheel
PYTHONPATH=src python3 -m toolwheel                    # the drop zone
PYTHONPATH=src python3 -m toolwheel --caps             # detected backends
```

## Tests

```bash
python3 -m venv --system-site-packages .venv && .venv/bin/pip install pytest ruff
.venv/bin/pytest                 # conversions skip when their backend is missing
.venv/bin/ruff check .
gjs -m tests/test_tap.js         # the Shell extension's key-tap detector
tests/e2e/run.sh convert WebP    # real drag + Shift tap in an isolated headless GNOME Shell
```

The end-to-end test starts its own GNOME Shell with separate settings, so your session
isn't touched. It uses the cairo renderer, because the headless GPU emulation is slow to
draw first frames; even so, about one run in three can miss for that reason.

## How it fits together

```
src/toolwheel/
  core/         pure Python, no GTK: registry, capability detection, job queue, naming
  operations/   one module per backend; every conversion is a declarative Operation
  ui/           the GSK-drawn wheel, windows, file actions, glass helpers, CSS
  cli.py        headless --list / --run / --caps
extensions/
  gnome-shell/  the drag-and-tap gesture
  nautilus/     the Files right-click item
```

Each conversion is data:

```python
Operation(id="image.to_webp", category=Category.CONVERT, label="WebP", group="Image",
          inputs=IMAGE_IN, needs=("magick",), output_ext="webp",
          build=lambda ctx: [[*ctx.tool("magick"), ctx.src, "-quality", "85", ctx.out("webp")]])
```

The UI only talks to the registry, so adding a format means adding one entry.

**The drag gesture.** On Wayland an app can't see drags in other windows or place its own
windows, but the shell can. The Shell extension watches for a Shift, Ctrl or Alt tap while
any drag is running, then calls the app over D-Bus (`org.gtk.Actions.Activate("summon")`),
moves the wheel window under the cursor and wiggles the pointer by a pixel. That wiggle
matters: a window that appears under a still pointer isn't told about the drag until the
mouse moves. The app reads the dragged files itself as `text/uri-list` and runs whatever
segment they're dropped on. The app stays resident from log-in (an autostart entry), so the
wheel opens instantly.

**Debugging the gesture:** `touch ~/.config/toolwheel/debug` turns on logging in both
the extension (see `journalctl --user -f | grep Toolwheel`) and the app
(`~/.config/toolwheel/debug.log`). Delete the file to turn it off. Changes to the
extension's code only load after you log out and back in.

## Settings

Options live in `~/.config/toolwheel/config.json`. Every key is optional:

```json
{
  "output_dir": "",          // empty = next to the original
  "image_quality": 85,
  "video_crf": 23,
  "audio_bitrate": "192k",
  "gif_fps": 12,
  "gif_width": 640,
  "pdf_dpi": 150,
  "auto_close_seconds": 4
}
```

## Install with Meson (system-wide or for packagers)

```bash
meson setup build --prefix=/usr
meson install -C build
```

Options: `-Dgnome_shell_extension=false`, `-Dnautilus_extension=false`, `-Dautostart=false`.

## Flatpak

Build it yourself. You need `flatpak-builder` (or the `org.flatpak.Builder` Flatpak)
and Flathub set up:

```bash
flatpak install --user flathub org.gnome.Sdk//50 org.gnome.Platform//50
flatpak-builder --user --install --force-clean build-dir build-aux/flatpak/io.github.jaideepp247.Toolwheel.json
flatpak run io.github.jaideepp247.Toolwheel --caps
```

The Flatpak bundles ffmpeg (x264, x265, LAME, Opus, VPx, AOM, dav1d), ImageMagick (HEIC,
AVIF, WebP, JPEG XL), poppler-utils, Ghostscript and pandoc. LibreOffice, Calibre, 7-Zip
and qpdf are too big or too niche to bundle, so Toolwheel uses them from the host when
they're installed there.

Sandbox notes:

- **Host tools need `org.freedesktop.Flatpak` access.** Toolwheel runs host programs with
  `flatpak-spawn --host`, and those run outside the sandbox with your full user rights.
  To refuse that (you lose only the host-only conversions):

  ```bash
  flatpak override --user --no-talk-name=org.freedesktop.Flatpak io.github.jaideepp247.Toolwheel
  ```

- **It can read and write your home folder**, so it can save results next to the
  originals. Other locations need, for example,
  `flatpak override --user --filesystem=/media io.github.jaideepp247.Toolwheel`.

- **Not included:** the Files right-click item (Nautilus can't load extensions from a
  sandbox) and the Shell extension (install it separately for the drag gesture).

## Screenshots

`scripts/screenshots.sh FILE docs/screenshots BACKGROUND` re-renders the README images.
Each shot opens a borderless window for about a second and renders it with the real GPU
renderer.
