#!/bin/bash
# Rebuild Armarium.app from source and reinstall it to the Desktop.
#   ./deploy.sh          → refresh the page only (fast; use after editing index.html)
#   ./deploy.sh --swift  → also recompile main.swift
#   ./deploy.sh --icon   → also re-render the icon from build/icon.html
set -e
cd "$(dirname "$0")"
SRC="$PWD"
B="$SRC/build"
APP="$B/Armarium.app"
DEST="$HOME/Desktop/Armarium.app"

if [[ "$*" == *--icon* ]]; then
  echo "→ rendering icon"
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --disable-gpu \
    --screenshot="$B/icon_1024.png" --window-size=1024,1024 \
    --default-background-color=00000000 --hide-scrollbars "file://$B/icon.html" >/dev/null 2>&1
  rm -rf "$B/Armarium.iconset" && mkdir "$B/Armarium.iconset"
  for s in 16 128 256 512 1024; do
    sips -z $s $s "$B/icon_1024.png" --out "$B/Armarium.iconset/icon_${s}x${s}.png" >/dev/null
  done
  sips -z 32 32   "$B/icon_1024.png" --out "$B/Armarium.iconset/icon_16x16@2x.png" >/dev/null
  cp "$B/Armarium.iconset/icon_16x16@2x.png" "$B/Armarium.iconset/icon_32x32.png"
  sips -z 64 64   "$B/icon_1024.png" --out "$B/Armarium.iconset/icon_32x32@2x.png" >/dev/null
  cp "$B/Armarium.iconset/icon_256x256.png" "$B/Armarium.iconset/icon_128x128@2x.png"
  cp "$B/Armarium.iconset/icon_512x512.png" "$B/Armarium.iconset/icon_256x256@2x.png"
  mv "$B/Armarium.iconset/icon_1024x1024.png" "$B/Armarium.iconset/icon_512x512@2x.png"
  iconutil -c icns "$B/Armarium.iconset" -o "$B/Armarium.icns"
  cp "$B/Armarium.icns" "$APP/Contents/Resources/Armarium.icns"
fi

if [[ "$*" == *--swift* ]]; then
  echo "→ compiling main.swift"
  swiftc "$B/main.swift" -o "$B/Armarium" \
    -framework Cocoa -framework WebKit -framework UserNotifications -O
  cp "$B/Armarium" "$APP/Contents/MacOS/Armarium"
fi

echo "→ bundling page"
cp "$SRC/index.html" "$APP/Contents/Resources/index.html"

echo "→ signing"
codesign --force --deep --sign - "$APP" 2>/dev/null

echo "→ installing to Desktop"
pkill -f "Armarium.app/Contents/MacOS/Armarium" 2>/dev/null || true
sleep 1
rm -rf "$DEST"
cp -R "$APP" "$DEST"

open "$DEST"
echo "✓ Armarium redeployed. Your books are untouched — they live in"
echo "  ~/Library/WebKit/com.elijahshriner.armarium/"
