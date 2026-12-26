plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val abi = (findProperty("abi") as String?) ?: "arm64-v8a"          // -Pabi=x86_64 for the emulator
val py = "3.13"
val pythonSource = file("../../termux/bin/taskmanager")                  // the same code that runs in Termux
val genAssets = layout.buildDirectory.dir("generated/tm/assets")
val genLibs = layout.buildDirectory.dir("generated/tm/jniLibs")

android {
    namespace = "io.github.richardyusan.taskmanager"
    compileSdk = 34

    defaultConfig {
        applicationId = "io.github.richardyusan.taskmanager"
        minSdk = 26
        targetSdk = 34
        versionCode = 2
        versionName = "1.0.1"
        ndk { abiFilters += abi }
    }
    sourceSets["main"].assets.srcDir(genAssets)
    sourceSets["main"].jniLibs.srcDir(genLibs)
    packaging { jniLibs { useLegacyPackaging = true } }            // the collector is a program, so it must exist as a file
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = py
        pip { install("pillow==11.0.0") }
    }
}

val copySource by tasks.registering(Sync::class) {
    from(pythonSource) { include("*.py", "icon.png") }
    into(genAssets.map { it.dir("tm") })
}

val buildLauncher by tasks.registering(Exec::class) {
    val ndk = System.getenv("ANDROID_NDK_LATEST_HOME") ?: System.getenv("ANDROID_NDK_HOME") ?: "ndk-not-found"
    val target = if (abi == "x86_64") "x86_64-linux-android26" else "aarch64-linux-android26"
    val src = file("src/main/cpp/launcher.c")
    val out = genLibs.get().file("$abi/libtmpython.so").asFile
    inputs.file(src)
    inputs.property("abi", abi)
    outputs.dir(genLibs)
    doFirst { out.parentFile.mkdirs() }
    commandLine("$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/clang", "--target=$target", "-O2", "-Wall", "-Werror", "-fPIE", "-pie", "-s",
        "-DPYLIB=\"libpython$py.so\"", "-Wl,-z,max-page-size=16384", "-o", out.path, src.path, "-ldl")
}

tasks.named("preBuild") { dependsOn(copySource, buildLauncher) }

dependencies {
    implementation("androidx.core:core:1.13.1")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
}
