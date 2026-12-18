import java.io.File

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.glowup.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.glowup.app"
        minSdk = 24
        targetSdk = 35
        versionCode = 3
        versionName = "1.1.1"
        ndk {
            // modern phones; keeps the APK small (numpy / pandas are native code)
            abiFilters += listOf("arm64-v8a")
        }
    }

    // One fixed key, so a new APK installs over the old one and keeps your data.
    // (Set GLOWUP_KEYSTORE / GLOWUP_KEYSTORE_PASSWORD in GitHub secrets to use your own key instead.)
    signingConfigs {
        create("glowup") {
            fun env(name: String): String? = System.getenv(name)?.takeIf { it.isNotBlank() }
            storeFile = File(env("GLOWUP_KEYSTORE") ?: File(rootDir, "glowup-release.keystore").path)
            storePassword = env("GLOWUP_KEYSTORE_PASSWORD") ?: "glowup-2026"
            keyAlias = env("GLOWUP_KEY_ALIAS") ?: "glowup"
            keyPassword = env("GLOWUP_KEY_PASSWORD") ?: env("GLOWUP_KEYSTORE_PASSWORD") ?: "glowup-2026"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("glowup")
        }
        debug {
            signingConfig = signingConfigs.getByName("glowup")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        buildConfig = true
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    lint {
        abortOnError = false
        checkReleaseBuilds = false
    }
    packaging {
        resources.excludes += listOf("META-INF/*.kotlin_module")
    }
}

// ---------------------------------------------------------------------------------------------
// GlowUp itself (the Flask app in ../../app) is copied into the build and shipped as Python source.
// Only what the phone needs: no tests, raw datasets, training tools or pickled models
// (the phone uses the JSON copies of the models).
val glowupSource = File(rootDir.parentFile, "app")
val stagedPython = layout.buildDirectory.dir("glowup-python")
val stageGlowUp by tasks.registering(Sync::class) {
    from(glowupSource) {
        into("app")
        exclude("**/__pycache__/**", "**/*.pyc", "**/tools/**", "**/data_sources/**",
                "**/*.pkl", "**/*.joblib", "**/tests/**")
    }
    into(stagedPython)
}
tasks.named("preBuild") { dependsOn(stageGlowUp) }
// Chaquopy's Python tasks (mergeReleasePythonSources, ...) read the staged copy: run the copy first
tasks.matching { it.name.contains("Python") }.configureEach { dependsOn(stageGlowUp) }

chaquopy {
    defaultConfig {
        version = "3.11"
        System.getenv("BUILD_PYTHON")?.takeIf { it.isNotBlank() }?.let { buildPython(it) }
        // GlowUp reads its data files (CSV, JSON, npz) next to the code, so it is extracted on first launch
        extractPackages("app")
        pip {
            install("flask==3.0.3")
            install("numpy")
            install("pandas")
        }
    }
    sourceSets {
        getByName("main") {
            srcDir("src/main/python")
            srcDir(stagedPython.get().asFile)
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
}
