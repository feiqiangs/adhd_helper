import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val keystorePropertiesFile = rootProject.file("keystore.properties")
val keystoreProperties = Properties()
if (keystorePropertiesFile.exists()) {
    keystoreProperties.load(keystorePropertiesFile.inputStream())
}

android {
    namespace = "com.adhd.shell"
    compileSdk = 35

    signingConfigs {
        create("release") {
            if (keystorePropertiesFile.exists()) {
                storeFile = rootProject.file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
            }
        }
    }

    defaultConfig {
        applicationId = "com.adhd.shell"
        minSdk = 26          // 悬浮窗 TYPE_APPLICATION_OVERLAY 需要 26+
        targetSdk = 35
        versionCode = 5
        versionName = "0.3.2"
    }

    buildTypes {
        debug {
            // 模拟器访问宿主机。真机安装包不带这个地址，打开后自己填。
            buildConfigField("String", "SERVER_BASE_URL", "\"http://10.0.2.2:8000\"")
        }
        release {
            // 默认不写死公网地址（避免进仓库）。本机打包可：
            // ./gradlew :app:assembleRelease -PADHD_SERVER_BASE_URL=http://你的域名:8443
            // 没传则打开后由用户填写。
            val releaseServer = (project.findProperty("ADHD_SERVER_BASE_URL") as String?)
                ?.trim()
                ?.trimEnd('/')
                .orEmpty()
            buildConfigField("String", "SERVER_BASE_URL", "\"$releaseServer\"")
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (keystorePropertiesFile.exists()) {
                signingConfig = signingConfigs.getByName("release")
            }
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
