#!/bin/bash
# Assemble a double-clickable macOS app bundle from the repository sources.
# Usage: scripts/pack-macos-app.sh [output.app]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/dist/L3250 Reset.app}"

rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"

cp "$ROOT/macos/Info.plist" "$OUT/Contents/Info.plist"
cp "$ROOT/macos/PkgInfo" "$OUT/Contents/PkgInfo"
cp "$ROOT/macos/L3250Reset" "$OUT/Contents/MacOS/L3250Reset"
chmod +x "$OUT/Contents/MacOS/L3250Reset"

cp "$ROOT/app.py" "$OUT/Contents/Resources/app.py"
cp "$ROOT/l3250_reset.py" "$OUT/Contents/Resources/l3250_reset.py"
cp "$ROOT/keys.example.json" "$OUT/Contents/Resources/keys.example.json"
cp "$ROOT/resources/AppIcon.icns" "$OUT/Contents/Resources/AppIcon.icns"
cp "$ROOT/resources/AppIcon.png" "$OUT/Contents/Resources/AppIcon.png"
cp -R "$ROOT/vendor" "$OUT/Contents/Resources/vendor"
cp -R "$ROOT/lib" "$OUT/Contents/Resources/lib"

# Convenience launcher next to the app, as in the original disk image
OUTDIR="$(cd "$(dirname "$OUT")" && pwd)"
cp "$ROOT/macos/L3250 Reset starten.command" "$OUTDIR/L3250 Reset starten.command"
cp "$ROOT/docs-first-run.txt" "$OUTDIR/ZUERST LESEN.txt"
cp "$ROOT/keys.example.json" "$OUTDIR/keys.example.json"
chmod +x "$OUTDIR/L3250 Reset starten.command"

echo "Built $OUT"
echo "First launch: right-click the app → Open → Open (the bundle is unsigned)."
