<div align="center">

<img src="data/icons/io.github.jaideepp247.Toolwheel.svg" width="112" alt="">

# Toolwheel

**Drop a file, pick a format.** An offline file converter for Linux with a frosted-glass wheel.

<img src="docs/screenshots/convert-dark.jpg" width="49%" alt="Convert wheel, dark"> <img src="docs/screenshots/convert-light.jpg" width="49%" alt="Convert wheel, light">

</div>

Open any file with Toolwheel and a glass wheel appears around it. Pick a format, press
<kbd>Enter</kbd>, and the result lands next to the original. Nothing is uploaded and
nothing is overwritten. Toolwheel runs the converters already on your system
(ImageMagick, ffmpeg, LibreOffice, poppler and others) and only shows what they can do.

## Features

| Ring | What's in it |
|---|---|
| **Convert** <kbd>⇧</kbd> | Images: PNG, JPG, WebP, AVIF, HEIC, JPEG XL, GIF, TIFF, BMP, ICO, PDF · Video: MP4, WebM, MKV, MOV, AVI, GIF · Audio: MP3, M4A, AAC, WAV, FLAC, OGG, Opus, AIFF · Documents, spreadsheets and slides (LibreOffice) · Markdown, HTML, EPUB (pandoc) · E-books (Calibre) · PDF to images, text or HTML · Subtitles · ZIP, TAR, 7z |
| **Tools** <kbd>Ctrl</kbd> | Compress, resize, rotate, flip, grayscale, strip metadata · merge, split, compress PDFs · combine images into a PDF · mute, snapshot, 720p for video · normalise audio · extract archives |
| **Actions** <kbd>Alt</kbd> | Open, Open With…, Copy, Copy Path, Show in Files, Move to…, Copy to…, Terminal here, Trash |

- **Keyboard first:** <kbd>←</kbd> <kbd>→</kbd> choose, <kbd>Enter</kbd> apply, <kbd>Esc</kbd> back or close, <kbd>1</kbd>–<kbd>9</kbd> pick directly. Tap <kbd>Shift</kbd>, <kbd>Ctrl</kbd> or <kbd>Alt</kbd> to switch rings. Type to search, so `we` jumps to WebP.
- **Batches:** select several files and each one is converted, in parallel. Merge-style tools get all of them at once.
- **Safe:** results go into a hidden temp folder first, then move to `name.webp`, `name (1).webp`, and so on. If a conversion fails, nothing is left behind.
- **Fast:** the core never imports GTK, the wheel is drawn on the GPU with GSK, and the app stays resident for a few minutes, so opening it again is instant.

## Install

### From source (per user, no root)

```bash
sudo apt install python3-gi gir1.2-adw-1 imagemagick poppler-utils ghostscript
git clone https://github.com/jaideepp247/toolwheel && cd toolwheel
scripts/install-local.sh
```

Recommended backends. Install as many as you like, and Toolwheel will pick them up:

```bash
sudo apt install ffmpeg libreoffice pandoc 7zip calibre python3-nautilus
```

Run `toolwheel --caps` to see what's detected and what you'd unlock.
`scripts/install-local.sh --remove` uninstalls.

### With Meson (system-wide or for packagers)

```bash
meson setup build --prefix=/usr
meson install -C build
```

### Flatpak

Not on Flathub yet (see the [roadmap](#roadmap)). Download `toolwheel.flatpak` from the
latest [Flatpak CI run](https://github.com/jaideepp247/toolwheel/actions/workflows/flatpak.yml)
and install it with:

```bash
flatpak install --user toolwheel.flatpak
```

Or build it yourself. You need `flatpak-builder` (or the `org.flatpak.Builder` Flatpak)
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

Two things to know about the sandbox:

- **Host tools need `org.freedesktop.Flatpak` access.** Toolwheel runs host programs
  with `flatpak-spawn --host`, and those run outside the sandbox with your full user
  rights. If you'd rather not allow that, revoke it; you lose only the host-only
  conversions:

  ```bash
  flatpak override --user --no-talk-name=org.freedesktop.Flatpak io.github.jaideepp247.Toolwheel
  ```

- **It can read and write your home folder**, so it can save results next to the
  originals. Files outside your home folder (other drives under `/media`, for example)
  need an extra `flatpak override --user --filesystem=/media io.github.jaideepp247.Toolwheel`.

The Files right-click item isn't part of the Flatpak, because Nautilus can't load
extensions from inside a sandbox. Use **Open With → Toolwheel** instead.

## Using it

**The Tangerine gesture:** start dragging a file (from Files, the desktop or any app)
and tap <kbd>Shift</kbd>, <kbd>Ctrl</kbd> or <kbd>Alt</kbd>. The wheel opens under the
cursor. Keep dragging onto a segment and drop. Hovering a group for a moment opens it,
and dropping in the middle cancels. Tap another key mid-drag to switch rings.

| How | What happens |
|---|---|
| **Drag a file + tap ⇧ / Ctrl / Alt** | The wheel opens under the cursor: Convert, Tools or Actions. Drop onto a segment. Needs the bundled GNOME Shell extension (installed by `install-local.sh`, active after your next log-in). |
| Files → right-click → **Convert with Toolwheel…** | The wheel opens over your desktop. Needs `python3-nautilus`; without it, use **Scripts → Convert with Toolwheel**. |
| Right-click → **Open With → Toolwheel** | Same, for any supported file type. |
| Launch **Toolwheel** from the app grid | A small glass drop zone. Drag files onto it, or press <kbd>Ctrl</kbd>+<kbd>O</kbd>. |
| A keyboard shortcut | Settings → Keyboard → Custom Shortcuts → command `toolwheel` opens the drop zone. |
| Terminal | `toolwheel photo.heic` opens the wheel. `toolwheel --list FILE` and `toolwheel --run image.to_webp FILE…` run without any UI, which suits scripts. |

> **How does the drag gesture work on Wayland?** Apps can't see drags in other windows
> or place their own windows, but the shell can. The small Toolwheel Shell extension
> (`extensions/gnome-shell/`) only watches for a modifier tap while a drag is running,
> wakes the app over D-Bus and puts the wheel under the cursor. Everything else happens
> in the app. Other desktops can still use every other entry point.

> **About the glass:** GNOME doesn't let apps blur what's behind their windows. The frost
> comes from layered translucency, rim lighting, shadows and grain. With the
> *Blur my Shell* extension you also get real background blur: add
> `io.github.jaideepp247.Toolwheel` to its *Applications* list.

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

## How it works

```
src/toolwheel/
  core/         pure Python, no GTK: registry, capability detection, job queue, naming
  operations/   one module per backend; every conversion is a declarative Operation
  ui/           the GSK-drawn wheel, windows, file actions, glass helpers, CSS
  cli.py        headless --list / --run / --caps
```

Each conversion is data:

```python
Operation(id="image.to_webp", category=Category.CONVERT, label="WebP", group="Image",
          inputs=IMAGE_IN, needs=("magick",), output_ext="webp",
          build=lambda ctx: [[*ctx.tool("magick"), ctx.src, "-quality", "85", ctx.out("webp")]])
```

The UI only ever talks to the registry, so adding a format means adding one entry.
See [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- [x] v0.1: Convert, Tools and Actions rings, glass UI, CLI, Files integration
- [ ] Preferences window (output folder, quality presets)
- [ ] Trim and crop with a small preview dialog
- [ ] Flatpak manifest and Flathub submission
- [ ] Translations (gettext)

## License

[GPL-3.0-or-later](LICENSE). Inspired by [Tangerine](https://tangerineformac.com/) for macOS.
Toolwheel is an independent project and not affiliated with it.
