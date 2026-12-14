plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.adhd.shell"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.adhd.shell"
        minSdk = 26          // 悬浮窗 TYPE_APPLICATION_OVERLAY 需要 26+
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0-prototype"
        // 服务端地址：真机调试改为云服务器地址；10.0.2.2 是模拟器访问宿主机
        buildConfigField("String", "SERVER_BASE_URL", "\"http://10.0.2.2:8000\"")
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { buildConfig = true }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    // WebSocket 长连接 + HTTP：OkHttp
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    // 结构化并发与后台任务
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
}
