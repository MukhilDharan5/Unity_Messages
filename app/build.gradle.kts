plugins { id("com.android.application"); id("org.jetbrains.kotlin.plugin.compose") }
android {
    namespace = "org.unityconnect.messages"
    compileSdk = 37
    defaultConfig {
        applicationId = "org.unityconnect.messages"
        minSdk = 31
        targetSdk = 37
        versionCode = 3
        versionName = "0.2.0"
        testInstrumentationRunner = "org.unityconnect.messages.diagnostics.InboxProbe"
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    testOptions { unitTests.isIncludeAndroidResources = true }
    signingConfigs.getByName("debug") {
        System.getenv("UNITY_MESSAGES_DEBUG_KEYSTORE")?.let { storeFile = file(it); storePassword = "android"; keyAlias = "androiddebugkey"; keyPassword = "android" }
    }
}
dependencies {
    implementation(project(":ipc"))
    implementation(platform("androidx.compose:compose-bom:2026.09.00"))
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.17")
    testImplementation("androidx.compose.ui:ui-test-junit4")
}
tasks.withType<Test>().configureEach {
    systemProperty("unity.messages.screenshots",rootProject.file("docs/screenshots").absolutePath)
}
