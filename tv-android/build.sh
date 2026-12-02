#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:?Android SDK requerido}}"
BT="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-35/android.jar"
mkdir -p build/classes build/dex build/res build/out
"$BT/aapt2" compile --dir res -o build/res/resources.zip
"$BT/aapt2" link -o build/unsigned.apk -I "$JAR" --manifest AndroidManifest.xml build/res/resources.zip
javac --release 8 -classpath "$JAR" -d build/classes $(find src -name '*.java')
"$BT/d8" --min-api 23 --lib "$JAR" --output build/dex $(find build/classes -name '*.class')
(cd build/dex && zip -q -j ../unsigned.apk classes.dex)
"$BT/zipalign" -f 4 build/unsigned.apk build/aligned.apk
KEY="${TV_SIGNING_KEYSTORE:-build/test-signing.jks}"
if [[ ! -f "$KEY" ]]; then
  if [[ -n "${TV_SIGNING_KEYSTORE:-}" ]]; then echo 'Missing signing keystore' >&2; exit 1; fi
  keytool -genkeypair -keystore "$KEY" -storepass android -keypass android -alias tvtest -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=Dr Revelo TV Test"
fi
export TV_STORE_PASSWORD="${TV_STORE_PASSWORD:-android}" TV_KEY_PASSWORD="${TV_KEY_PASSWORD:-android}"
"$BT/apksigner" sign --ks "$KEY" --ks-key-alias "${TV_KEY_ALIAS:-tvtest}" --ks-pass env:TV_STORE_PASSWORD --key-pass env:TV_KEY_PASSWORD --out build/out/dr-revelo-tv.apk build/aligned.apk
"$BT/apksigner" verify --verbose --print-certs build/out/dr-revelo-tv.apk
(cd build/out && sha256sum dr-revelo-tv.apk > dr-revelo-tv.apk.sha256)
