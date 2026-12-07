#!/usr/bin/env bash
# Install Toolwheel for the current user, no root and no build tools needed.
#   scripts/install-local.sh            install or update
#   scripts/install-local.sh --remove   uninstall
set -euo pipefail

APP_ID=io.github.jaideepp247.Toolwheel
SRC=$(cd "$(dirname "$0")/.." && pwd)
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
BIN=$HOME/.local/bin
PKG=$DATA/toolwheel

files=(
  "$BIN/toolwheel"
  "$DATA/applications/$APP_ID.desktop"
  "$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"
  "$DATA/icons/hicolor/symbolic/apps/$APP_ID-symbolic.svg"
  "$DATA/nautilus-python/extensions/toolwheel-nautilus.py"
  "$DATA/nautilus/scripts/Convert with Toolwheel"
  "$DATA/dbus-1/services/$APP_ID.service"
  "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$APP_ID-autostart.desktop"
)
EXT_UUID=toolwheel@jaideepp247.github.io
EXT_DIR=$DATA/gnome-shell/extensions/$EXT_UUID

refresh() {
  update-desktop-database -q "$DATA/applications" 2>/dev/null || true
  gtk-update-icon-cache -q -t "$DATA/icons/hicolor" 2>/dev/null || true
}

if [[ ${1:-} == --remove ]]; then
  gnome-extensions disable "$EXT_UUID" 2>/dev/null || true
  pkill -f "$BIN/toolwheel" 2>/dev/null || true
  rm -rf "$PKG" "$EXT_DIR"
  rm -f "${files[@]}"
  refresh
  echo "Toolwheel removed."
  exit 0
fi

python3 - <<'EOF' || { echo "Toolwheel needs GTK 4 and libadwaita for Python: sudo apt install python3-gi gir1.2-adw-1"; exit 1; }
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa
EOF

mkdir -p "$BIN" "$PKG" "$DATA/applications" "$DATA/icons/hicolor/scalable/apps" \
         "$DATA/icons/hicolor/symbolic/apps"
rm -rf "$PKG/toolwheel"
cp -r "$SRC/src/toolwheel" "$PKG/"
find "$PKG" -name __pycache__ -prune -exec rm -rf {} +

sed "s|@PKGDATADIR@|$PKG|" "$SRC/toolwheel.in" > "$BIN/toolwheel"
chmod +x "$BIN/toolwheel"
sed "s|@BINDIR@|$BIN|g" "$SRC/data/$APP_ID.desktop.in" > "$DATA/applications/$APP_ID.desktop"
cp "$SRC/data/icons/$APP_ID.svg" "$DATA/icons/hicolor/scalable/apps/"
cp "$SRC/data/icons/$APP_ID-symbolic.svg" "$DATA/icons/hicolor/symbolic/apps/"

# Files integration: a proper menu item when nautilus-python is present, else a script.
has_nautilus_python() {  # the typelib version moves (4.0, 4.1…); the plugin library does not
  compgen -G "/usr/lib/*/nautilus/extensions-4/libnautilus-python.so" >/dev/null ||
    compgen -G "/usr/lib*/nautilus/extensions-4/libnautilus-python.so" >/dev/null
}
if has_nautilus_python; then
  mkdir -p "$DATA/nautilus-python/extensions"
  cp "$SRC/extensions/nautilus/toolwheel-nautilus.py" "$DATA/nautilus-python/extensions/"
  rm -f "$DATA/nautilus/scripts/Convert with Toolwheel"  # superseded by the menu item
  files_hint="right-click → Convert with Toolwheel… (run 'nautilus -q' once)"
else
  mkdir -p "$DATA/nautilus/scripts"
  cat > "$DATA/nautilus/scripts/Convert with Toolwheel" <<EOS
#!/usr/bin/env bash
mapfile -t files <<< "\$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS"
exec "$BIN/toolwheel" "\${files[@]}"
EOS
  chmod +x "$DATA/nautilus/scripts/Convert with Toolwheel"
  files_hint="right-click → Scripts → Convert with Toolwheel (install python3-nautilus for a top-level item)"
fi

# D-Bus activation: lets the Shell extension wake the app instantly on a drag.
mkdir -p "$DATA/dbus-1/services"
sed "s|@BINDIR@|$BIN|g" "$SRC/data/$APP_ID.service.in" > "$DATA/dbus-1/services/$APP_ID.service"

# GNOME Shell extension for the drag gesture (drag a file, tap Shift/Ctrl/Alt).
drag_hint="not installed (GNOME Shell not found)"
if command -v gnome-shell >/dev/null; then
  rm -rf "$EXT_DIR"
  mkdir -p "$(dirname "$EXT_DIR")"
  cp -r "$SRC/extensions/gnome-shell/$EXT_UUID" "$EXT_DIR"
  if gnome-extensions enable "$EXT_UUID" 2>/dev/null; then
    drag_hint="drag a file and tap Shift, Ctrl or Alt"
  else
    # A running shell only discovers new extensions at log-in; enable it for then.
    current=$(gsettings get org.gnome.shell enabled-extensions)
    if [[ $current != *"$EXT_UUID"* ]]; then
      if [[ $current == "@as []" || $current == "[]" ]]; then
        gsettings set org.gnome.shell enabled-extensions "['$EXT_UUID']"
      else
        gsettings set org.gnome.shell enabled-extensions "${current%]}, '$EXT_UUID']"
      fi
    fi
    drag_hint="log out and back in once, then drag a file and tap Shift, Ctrl or Alt"
  fi
fi

# Start at log-in and stay resident, so the drag gesture is instant every time.
AUTOSTART=${XDG_CONFIG_HOME:-$HOME/.config}/autostart
mkdir -p "$AUTOSTART"
sed "s|@BINDIR@|$BIN|g" "$SRC/data/$APP_ID-autostart.desktop.in" > "$AUTOSTART/$APP_ID-autostart.desktop"
# Restart the background copy now so it runs the code just installed.
pkill -f "$BIN/toolwheel --gapplication-service" 2>/dev/null || true
if [[ -n ${WAYLAND_DISPLAY:-}${DISPLAY:-} ]]; then
  setsid -f "$BIN/toolwheel" --gapplication-service >/dev/null 2>&1 || true
fi

refresh
echo "Toolwheel installed."
echo "  • Runs in the background from log-in (remove: $AUTOSTART/$APP_ID-autostart.desktop)"
echo "  • Drag gesture: $drag_hint"
echo "  • Files: $files_hint"
echo "  • Any file: right-click → Open With → Toolwheel"
echo "  • Drop zone: launch Toolwheel from the app grid, or bind 'toolwheel' to a shortcut"
"$BIN/toolwheel" --caps | tail -n 3
