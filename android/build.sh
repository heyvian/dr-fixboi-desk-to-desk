#!/usr/bin/env bash
set -euo pipefail

sdk=${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Android SDK required}}
root=$(cd "$(dirname "$0")/.." && pwd)
source="$root/android"
out="$root/dist"
tools="$sdk/build-tools/35.0.0"
api="$sdk/platforms/android-35/android.jar"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
version=$(cd "$root" && python3 -c 'from engine import VERSION; print(VERSION)')
version_code=$(echo "$version" | awk -F. '{print 1+$1*1000000+$2*1000+$3}')
jar="$work/zxing.jar"
engine_version=$(cd "$root" && python3 -c 'from engine import ENGINE_VERSION; print(ENGINE_VERSION)')
engine_archive="$work/syncthing-source.tar.gz"

mkdir -p "$out" "$work/classes" "$work/dex" "$work/generated"
if [ -n "${DESK_ANDROID_ZXING_JAR:-}" ]; then
  cp "$DESK_ANDROID_ZXING_JAR" "$jar"
else
  curl -fsSL --retry 3 https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar -o "$jar"
fi
printf '%s  %s\n' '8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82' "$jar" | sha256sum --check
if [ -n "${DESK_ANDROID_ENGINE_SOURCE:-}" ]; then
  cp "$DESK_ANDROID_ENGINE_SOURCE" "$engine_archive"
else
  curl -fsSL --retry 3 "https://github.com/syncthing/syncthing/releases/download/v$engine_version/syncthing-source-v$engine_version.tar.gz" -o "$engine_archive"
fi
printf '%s  %s\n' '5b84abd0e8b187f618fb2c38c37fa37ce0b377a275d3e0b981bad94176a24afa' "$engine_archive" | sha256sum --check
tar -xzf "$engine_archive" -C "$work"
mkdir -p "$work/native/lib/arm64-v8a"
(
  cd "$work/syncthing"
  GOOS=android GOARCH=arm64 CGO_ENABLED=0 "${DESK_ANDROID_GO:-go}" build -buildvcs=false -mod=vendor -trimpath \
    -tags noupgrade -ldflags "-checklinkname=0 -s -w -X github.com/syncthing/syncthing/lib/build.Version=v$engine_version" \
    -o "$work/native/lib/arm64-v8a/libsyncthing.so" ./cmd/syncthing
)
cp -R "$source/res" "$work/res"
mkdir "$work/res/drawable-nodpi"
cp "$root/docs/desk-to-desk.png" "$work/res/drawable-nodpi/desk_to_desk.png"

"$tools/aapt2" compile --dir "$work/res" -o "$work/resources.zip"
"$tools/aapt2" link --manifest "$source/AndroidManifest.xml" -I "$api" --java "$work/generated" \
  --min-sdk-version 26 --target-sdk-version 35 --version-code "$version_code" --version-name "$version" \
  -o "$work/base.apk" "$work/resources.zip"
javac -source 8 -target 8 -Xlint:-options -classpath "$api:$jar" -d "$work/classes" \
  "$source"/src/*.java "$work/generated/com/drfixboi/desktodesk/wake/R.java"
jar cf "$work/desk-to-desk.jar" -C "$work/classes" .
"$tools/d8" --release --min-api 26 --lib "$api" --output "$work/dex" "$work/desk-to-desk.jar" "$jar"
(cd "$work/dex" && zip -q "$work/base.apk" classes*.dex)
(cd "$source" && zip -q "$work/base.apk" ZXing-LICENSE.txt)
(cd "$work/syncthing" && zip -q "$work/base.apk" LICENSE AUTHORS)
(cd "$work/native" && zip -q "$work/base.apk" lib/arm64-v8a/libsyncthing.so)
"$tools/zipalign" -f -P 16 4 "$work/base.apk" "$work/aligned.apk"

export DESK_WAKE_TEST_PASSWORD='desk-to-desk-ci-only'
keytool -genkeypair -alias wake-sender -keyalg RSA -keysize 2048 -validity 365 \
  -dname 'CN=Desk to Desk CI' -keystore "$work/signing.p12" -storepass:env DESK_WAKE_TEST_PASSWORD
apk="$work/verified.apk"
"$tools/apksigner" sign --ks "$work/signing.p12" --ks-key-alias wake-sender \
  --ks-pass env:DESK_WAKE_TEST_PASSWORD --out "$apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose "$apk"
"$tools/aapt2" dump badging "$apk" | sed -n '1,4p'
cp "$work/aligned.apk" "$out/Desk-to-Desk-Android-unsigned.apk"
(cd "$out" && sha256sum Desk-to-Desk-Android-unsigned.apk > Desk-to-Desk-Android-unsigned.sha256)
