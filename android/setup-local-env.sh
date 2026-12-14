#!/usr/bin/env bash
# 本地 Android 编译环境一键配置（macOS arm64）
# 用法：source setup-local-env.sh   （用 source 让环境变量留在当前 shell）
# 说明：工具链装在 $HOME/.adhd-tools（JDK + Gradle），SDK 在 $HOME/Library/Android/sdk

export JAVA_HOME="$HOME/.adhd-tools/jdk-17/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$HOME/.adhd-tools/gradle-8.9/bin:$PATH"

echo "JAVA_HOME=$JAVA_HOME"
echo "ANDROID_HOME=$ANDROID_HOME"
java -version 2>&1 | head -1
