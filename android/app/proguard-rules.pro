# H5 JS Bridge：保留 JS 接口方法名与注解，否则混淆后 JS 调不到
-keepattributes *Annotation*
-keepattributes JavascriptInterface
-keep class com.adhd.shell.bridge.** { *; }
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
