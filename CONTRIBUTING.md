# Contributing to Toolwheel

Thanks for helping! Toolwheel is plain Python with GTK 4 and libadwaita, so there's no
build step for development.

## Run from the checkout

```bash
PYTHONPATH=src python3 -m toolwheel path/to/file.png   # the wheel
PYTHONPATH=src python3 -m toolwheel                    # the drop zone
PYTHONPATH=src python3 -m toolwheel --caps             # detected backends
```

## Tests and lint

```bash
python3 -m venv --system-site-packages .venv && .venv/bin/pip install pytest ruff
.venv/bin/pytest            # conversions skip when their backend is missing
.venv/bin/ruff check .
```

`tests/test_ui.py` drives the wheel's keyboard logic and needs a display. Without one it skips.

## Add a converter in about ten lines

1. Pick the backend module in `src/toolwheel/operations/`, or create one and add it to
   `MODULES` in `operations/__init__.py`.
2. Declare an `Operation`:

   ```python
   Operation(
       id="image.to_qoi",                 # unique, "<family>.<verb>"
       category=Category.CONVERT,         # CONVERT, TOOL or ACTION
       label="QOI",                       # what the wheel shows
       group="Image",                     # sub-ring name when the ring gets crowded
       inputs=IMAGE_IN,                   # accepted kinds (lower-case extensions)
       needs=("magick",),                 # tools from core/capabilities.py TOOLS
       output_ext="qoi",
       build=lambda ctx: [[*ctx.tool("magick"), ctx.src, ctx.out("qoi")]],
   )
   ```

3. Run `pytest`. `test_every_builder_produces_argv` checks your builder automatically.
   Add an end-to-end case to `tests/test_conversions.py` if the backend is common.

Rules for builders:

- **Write only inside `ctx.workdir`.** Use `ctx.out(ext)` for single results. For several
  files, write them all into the work dir and they're collected into a folder. The job
  runner moves results to their final, non-clashing names.
- **Return argv lists, never shell strings.** File names with spaces, quotes or leading
  dashes must stay single arguments.
- Use `ctx.tool(name)` instead of hard-coding paths. It resolves `magick` vs `convert`,
  and the host tools under Flatpak.
- Set `progress="ffmpeg"` for ffmpeg pipelines to get a real progress ring.
- Set `exclusive="<key>"` if the tool can't run twice at once (LibreOffice does this).
- Pure-Python work goes in `func=` instead of `build=`. It runs on a worker thread.

A new external tool needs an entry in `TOOLS` (and `APT_PACKAGES`) in
`src/toolwheel/core/capabilities.py`.

## UI changes

The wheel is drawn in `ui/wheel.py` with GSK render nodes. Glass colours live in
`ui/glass.py` and the pills and scrim in `ui/style.css`. To regenerate the README
screenshots, run `scripts/screenshots.sh FILE docs/screenshots BACKGROUND`. Each shot
opens a borderless window for about a second.

## Pull requests

- Keep the core (`src/toolwheel/core`) free of GTK imports.
- One feature per PR, with tests where possible.
- By contributing you agree your work is licensed under GPL-3.0-or-later.
