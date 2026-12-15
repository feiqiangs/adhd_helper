#!/usr/bin/env bash
# 打一个可拷到小米手机上直接安装的签名 APK。
# 真机包不写死服务器地址，第一次打开时在手机上填写。
set -euo pipefail

cd "$(dirname "$0")"
# shellcheck disable=SC1091
source setup-local-env.sh

PROPS="$PWD/keystore.properties"
STORE="$PWD/keystore/adhd-release.jks"
if [[ ! -f "$PROPS" || ! -f "$STORE" ]]; then
  mkdir -p "$PWD/keystore"
  pass="$(openssl rand -hex 16)"
  keytool -genkeypair -v \
    -keystore "$STORE" \
    -alias adhd \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass "$pass" -keypass "$pass" \
    -dname "CN=ADHD Helper, OU=Personal, O=Personal, C=CN"
  cat > "$PROPS" <<EOF
storeFile=keystore/adhd-release.jks
storePassword=${pass}
keyAlias=adhd
keyPassword=${pass}
EOF
  chmod 600 "$PROPS" "$STORE"
  echo "已生成本机签名。以后覆盖安装要留着 android/keystore/，不要删。"
fi

./gradlew assembleRelease
mkdir -p "$PWD/../dist"
cp -f app/build/outputs/apk/release/app-release.apk "$PWD/../dist/adhd-helper.apk"
ls -lh "$PWD/../dist/adhd-helper.apk"
