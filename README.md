<div align="center">

<img src="data/icons/io.github.jaideepp247.Toolwheel.svg" width="96" alt="">

# Toolwheel

**Drag a file. Tap a key. Drop it on the wheel.**

An offline file converter for Linux with a frosted-glass wheel.

<img src="docs/screenshots/demo.gif" width="520" alt="The Toolwheel wheel: choosing WebP, converting, done">

</div>

Start dragging any file, tap <kbd>Shift</kbd>, and a wheel of formats opens under your
cursor. Drop the file onto WebP, PDF, MP3 or whatever you need, and the result appears
right next to the original. Everything runs on your computer: nothing is uploaded and
nothing is overwritten.

## How to use it

1. Start dragging a file, from Files, the desktop or any app.
2. Tap a key while still holding the mouse button:

   | Key | Ring |
   |---|---|
   | <kbd>Shift</kbd> | **Convert:** images, video, audio, documents, e-books, archives |
   | <kbd>Ctrl</kbd> | **Tools:** compress, resize, rotate, merge or split PDFs, strip metadata… |
   | <kbd>Alt</kbd> | **Actions:** copy, copy path, move, open a terminal here, show in Files… |

3. Drop it on a segment. Drop in the middle to cancel.

You can also right-click a file in Files and choose **Convert with Toolwheel…**, or open
Toolwheel from the app grid and drop files on it. In the wheel, the arrow keys and
<kbd>Enter</kbd> work too, and typing searches (`we` finds WebP).

## Install

On Ubuntu 25.04 or newer, or another distro with GNOME 48+:

```bash
sudo apt install python3-gi gir1.2-adw-1 imagemagick poppler-utils ghostscript librsvg2-common
git clone https://github.com/jaideepp247/toolwheel && cd toolwheel
scripts/install-local.sh
```

Then **log out and back in once** to turn on the drag gesture.

Add more formats at any time, and Toolwheel picks them up automatically:

```bash
sudo apt install ffmpeg libreoffice pandoc 7zip calibre python3-nautilus
```

`toolwheel --caps` shows what's available. `scripts/install-local.sh --remove` uninstalls.

A Flatpak is attached to each [release](https://github.com/jaideepp247/toolwheel/releases).
It covers images, video, audio, PDFs and Markdown, but not office documents, e-books, the
drag gesture or the Files menu; see [the packaging notes](docs/DEVELOPMENT.md#flatpak).

## What it converts

| | |
|---|---|
| **Images** | PNG, JPG, WebP, AVIF, HEIC, JPEG XL, GIF, TIFF, BMP, ICO, PDF |
| **Video** | MP4, WebM, MKV, MOV, AVI, GIF, plus audio from video |
| **Audio** | MP3, M4A, AAC, WAV, FLAC, OGG, Opus, AIFF |
| **Documents** | Word, spreadsheets and slides (LibreOffice) · Markdown, HTML, EPUB (pandoc) · e-books (Calibre) · PDF to images or text |
| **Archives** | ZIP, TAR, 7z, and extracting them |

Toolwheel uses the converters installed on your system and only shows what they can do.

## Good to know

- **The drag gesture needs GNOME 48 or newer.** It comes from a small
  GNOME Shell extension that the installer sets up. On other desktops everything else
  still works.
- **Toolwheel runs in the background** from log-in, so the wheel opens instantly. To stop
  that, delete `~/.config/autostart/io.github.jaideepp247.Toolwheel-autostart.desktop`.
- **Real glass blur:** with the *Blur my Shell* extension, add
  `io.github.jaideepp247.Toolwheel` to its *Applications* list.

## Contributing

Bug reports, ideas and new converters are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md)
and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## License

[GPL-3.0-or-later](LICENSE). Inspired by [Tangerine](https://tangerineformac.com/) for
macOS. Toolwheel is an independent project and not affiliated with it.
