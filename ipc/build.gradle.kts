plugins { id("com.android.library") }
android {
    namespace = "org.unityconnect.messages.ipc"
    compileSdk = 37
    defaultConfig { minSdk = 31 }
    buildFeatures { aidl = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}
