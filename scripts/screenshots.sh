#!/usr/bin/env bash
# Render README screenshots with the real GPU renderer. Each shot opens a borderless
# window for about a second, renders it to PNG in-process, and closes it.
# usage: scripts/screenshots.sh FILE OUTDIR [BACKGROUND]
set -euo pipefail
file=$1; out=$2; bg=${3:-}
mkdir -p "$out"
here=$(cd "$(dirname "$0")/.." && pwd)
shoot() { timeout 30 python3 "$here/scripts/screenshot.py" "$file" "$@" ${bg:+--background "$bg"}; }
shoot "$out/convert-dark.png" --state choose --theme dark
shoot "$out/convert-light.png" --state choose --theme light
shoot "$out/tools-dark.png" --state choose --category tool --select 0
shoot "$out/actions-dark.png" --state choose --category action --select 2
shoot "$out/running-dark.png" --state running
shoot "$out/done-dark.png" --state done
shoot "$out/drop-dark.png" --state drop
