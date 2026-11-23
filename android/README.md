# Day Android scaffold

This project contains one Android app module. Its debug launcher opens the static Day startup surface. The scaffold uses `com.day.scaffold` as its provisional namespace and application ID.

Install Eclipse Temurin **17.0.21.1+2** and set `JAVA_HOME` to that JDK. In Android Studio, choose the same JDK as the Gradle JDK. Install the Android SDK command-line tools, then set `ANDROID_HOME` to that SDK location. From the SDK's command-line tools directory, use `sdkmanager` to install `platforms;android-36`, `build-tools;35.0.0`, and `platform-tools`. Accept the applicable SDK licenses. Android Studio can also supply the SDK path through the ignored `local.properties` file.

From `android/`, run the checked-in Gradle wrapper:

```sh
./gradlew --version
./gradlew :app:assembleDebug :app:lintDebug :app:testDebugUnitTest
```

On Windows, substitute `gradlew.bat` for `./gradlew`. The first run needs access to the Gradle distribution, Google Maven and Maven Central. The unit-test task currently reports `NO-SOURCE` because the scaffold has no unit tests.

For startup verification on an API 26 or newer device or emulator, use the SDK's `adb`:

```sh
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell monkey -p com.day.scaffold -c android.intent.category.LAUNCHER 1
```

Confirm that the app launches and renders the Day label. Debug assembly uses the Android tooling's local debug signing. The build requires no production credentials.

The wrapper pins Gradle 8.13 and its distribution SHA-256. The committed wrapper JAR matches Gradle's published SHA-256 `81a82aaea5abcc8ff68b3dfcb58b3c3c429378efd98e7433460610fecd7ae45f`. See the [published checksum](https://services.gradle.org/distributions/gradle-8.13-wrapper.jar.sha256) and [Day's approved toolchain baseline](../docs/development/toolchain-baseline.md).
