// 顶层构建文件：集中声明插件版本，避免各模块版本漂移
plugins {
    id("com.android.application") version "8.6.1" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
}
