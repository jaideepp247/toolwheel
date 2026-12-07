#!/usr/bin/env bash
# End-to-end test of the drag gesture in an isolated, headless GNOME Shell (cairo renderer
# by default: the headless GPU emulation is slow to produce first frames and makes runs flaky).
# Your real session, settings and extensions are not touched.
#   tests/e2e/run.sh [ring] [target-label]     e.g. tests/e2e/run.sh convert WebP
set -euo pipefail
ring=${1:-convert}; label=${2:-WebP}
repo=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d /tmp/toolwheel-e2e.XXXXXX)
export XDG_CONFIG_HOME=$work/config XDG_DATA_HOME=$work/data XDG_CACHE_HOME=$work/cache \
       XDG_STATE_HOME=$work/state XDG_RUNTIME_DIR=$work/run
mkdir -p "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME/gnome-shell/extensions" && chmod 700 "$XDG_RUNTIME_DIR"
cp -r "$repo/extensions/gnome-shell/toolwheel@jaideepp247.github.io" "$XDG_DATA_HOME/gnome-shell/extensions/"
magick -size 320x200 gradient:teal-violet "$work/photo.png"
# Cold start like a real install: the app is not running; D-Bus activates it.
mkdir -p "$XDG_DATA_HOME/dbus-1/services" "$work/bin"
printf '#!/bin/sh\nGSK_RENDERER=${E2E_RENDERER:-cairo} TOOLWHEEL_DEBUG=1 PYTHONPATH=%s/src exec python3 -m toolwheel "$@" >>%s/app.log 2>&1\n' "$repo" "$work" > "$work/bin/toolwheel"
chmod +x "$work/bin/toolwheel"
sed "s|@BINDIR@|$work/bin|" "$repo/data/io.github.jaideepp247.Toolwheel.service.in" \
  > "$XDG_DATA_HOME/dbus-1/services/io.github.jaideepp247.Toolwheel.service"

read -r index count <<<"$(PYTHONPATH=$repo/src:$repo python3 - "$work/photo.png" "$ring" "$label" <<'PY'
import sys
import toolwheel.ui  # noqa: F401
from pathlib import Path
from toolwheel.core.capabilities import Capabilities
from toolwheel.core.registry import Category
from toolwheel.operations import load_registry
from toolwheel.ui.view import build_items
reg = load_registry(extra=("toolwheel.ui.actions",))
items = build_items(reg.for_files([Path(sys.argv[1])], Capabilities())[Category(sys.argv[2])])
print([i.label for i in items].index(sys.argv[3]), len(items))
PY
)"
echo "target: $label = segment $index of $count"

dbus-run-session -- bash -s "$repo" "$work" "$ring" "$index" "$count" <<'INNER'
set -euo pipefail
repo=$1; work=$2; ring=$3; index=$4; count=$5
gsettings set org.gnome.shell enabled-extensions "['toolwheel@jaideepp247.github.io']"
gsettings set org.gnome.shell welcome-dialog-last-shown-version '999'
TOOLWHEEL_DEBUG=1 gnome-shell --headless --virtual-monitor 1280x800 --wayland-display=toolwheel-e2e --no-x11 \
  >"$work/shell.log" 2>&1 &
shell=$!
for _ in $(seq 50); do [ -S "$XDG_RUNTIME_DIR/toolwheel-e2e" ] && break; sleep 0.2; done
sleep 3
export WAYLAND_DISPLAY=toolwheel-e2e GDK_BACKEND=wayland
gnome-extensions info toolwheel@jaideepp247.github.io | grep -E "State|Enabled" || true
python3 "$repo/tests/e2e/drag_source.py" "$work/photo.png" >"$work/source.log" 2>&1 &
sleep 3
python3 "$repo/tests/e2e/drive.py" "$ring" "$index" "$count" 460 "${E2E_WAIT:-2.5}"
sleep 4
# extensions.gnome.org reviewers require a clean disable(): exercise it.
gnome-extensions disable toolwheel@jaideepp247.github.io && sleep 1 && echo "extension disabled cleanly"
kill $shell 2>/dev/null || true
INNER

echo "--- results in $work"
ls "$work"
echo "--- source.log"; cat "$work/source.log"
echo "--- app.log"; grep -v -E "^$|VK_SUBOPTIMAL" "$work/app.log" | tail -20 || true
echo "--- shell.log (toolwheel lines)"; grep -i -E "toolwheel|extension.*error|JS ERROR" "$work/shell.log" | tail -20 || true
