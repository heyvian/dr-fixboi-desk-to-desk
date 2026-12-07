#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."
version="$(python3 -c 'from engine import VERSION; print(VERSION)')"
sdk="$(xcrun --sdk macosx --show-sdk-path)"
build="$(mktemp -d)"
trap 'rm -rf "$build"' EXIT
image="$build/image"
app="$image/Desk to Desk.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" dist
ln -s /Applications "$image/Applications"
resources="$app/Contents/Resources"

cp macos/Info.plist "$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string $version" "$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleVersion string $version" "$app/Contents/Info.plist"
plutil -lint "$app/Contents/Info.plist"

iconset="$build/DeskToDesk.iconset"
mkdir "$iconset"
for size in 16 32 128 256 512; do
    dimensions="$(printf '%sx%s' "$size" "$size")"
    sips -z "$size" "$size" docs/desk-to-desk.png --out "$iconset/icon_$dimensions.png" >/dev/null
    retina=$((size * 2))
    sips -z "$retina" "$retina" docs/desk-to-desk.png --out "$iconset/icon_$dimensions@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o "$resources/DeskToDesk.icns"

python3 -m macos.package_sync "$resources"
"$resources/Python/$(uname -m)/python/bin/python3" -E -s -B \
    tests/mac_sync_integration.py "$resources/Sync"
xcrun swiftc -parse-as-library macos/SyncBridge.swift tests/mac_sync_bridge.swift -o "$build/sync-bridge-test"
"$build/sync-bridge-test" "$resources"

xcrun swiftc -parse-as-library macos/Tailnet.swift tests/mac_tailnet.swift -o "$build/tailnet-test"
"$build/tailnet-test"
for architecture in arm64 x86_64; do
    xcrun swiftc -target "$architecture-apple-macos13.0" -sdk "$sdk" -parse-as-library -O \
        macos/Tailnet.swift macos/DeskToDesk.swift macos/FileSync.swift macos/SyncBridge.swift -o "$build/DeskToDesk-$architecture"
done
xcrun lipo -create "$build/DeskToDesk-arm64" "$build/DeskToDesk-x86_64" -output "$app/Contents/MacOS/DeskToDesk"
xcrun lipo "$app/Contents/MacOS/DeskToDesk" -verify_arch arm64 x86_64
codesign --force --sign - "$app"
codesign --verify --strict "$app"

hdiutil create -ov -volname "Desk to Desk" -srcfolder "$image" -format UDZO dist/Desk-to-Desk-macOS.dmg
hdiutil verify dist/Desk-to-Desk-macOS.dmg
(
    cd dist
    shasum -a 256 Desk-to-Desk-macOS.dmg > Desk-to-Desk-macOS.sha256
)
