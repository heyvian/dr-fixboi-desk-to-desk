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

mkdir -p "$out" "$work/classes" "$work/dex" "$work/generated"
curl -fsSL --retry 3 https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar -o "$jar"
printf '%s  %s\n' '8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82' "$jar" | sha256sum --check
cp -R "$source/res" "$work/res"
mkdir "$work/res/drawable-nodpi"
cp "$root/docs/desk-to-desk.png" "$work/res/drawable-nodpi/desk_to_desk.png"

"$tools/aapt2" compile --dir "$work/res" -o "$work/resources.zip"
"$tools/aapt2" link --manifest "$source/AndroidManifest.xml" -I "$api" --java "$work/generated" \
  --min-sdk-version 26 --target-sdk-version 35 --version-code "$version_code" --version-name "$version" \
  -o "$work/base.apk" "$work/resources.zip"
javac -source 8 -target 8 -bootclasspath "$api" -classpath "$jar" -d "$work/classes" \
  "$source"/src/*.java "$work/generated/com/drfixboi/desktodesk/wake/R.java"
jar cf "$work/wake-sender.jar" -C "$work/classes" .
"$tools/d8" --release --min-api 26 --lib "$api" --output "$work/dex" "$work/wake-sender.jar" "$jar"
(cd "$work/dex" && zip -q "$work/base.apk" classes*.dex)
(cd "$source" && zip -q "$work/base.apk" ZXing-LICENSE.txt)
"$tools/zipalign" -f 4 "$work/base.apk" "$work/aligned.apk"

export DESK_WAKE_TEST_PASSWORD='desk-to-desk-ci-only'
keytool -genkeypair -alias wake-sender -keyalg RSA -keysize 2048 -validity 365 \
  -dname 'CN=Desk to Desk CI' -keystore "$work/signing.p12" -storepass:env DESK_WAKE_TEST_PASSWORD
apk="$work/verified.apk"
"$tools/apksigner" sign --ks "$work/signing.p12" --ks-key-alias wake-sender \
  --ks-pass env:DESK_WAKE_TEST_PASSWORD --out "$apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose "$apk"
"$tools/aapt2" dump badging "$apk" | sed -n '1,4p'
cp "$work/aligned.apk" "$out/Desk-to-Desk-Wake-Sender-unsigned.apk"
(cd "$out" && sha256sum Desk-to-Desk-Wake-Sender-unsigned.apk > Desk-to-Desk-Wake-Sender-unsigned.sha256)
