# Day Android scaffold

This project contains one Android app module. The launcher opens authentication and the connected meetup experience when configured. Production backend and Google client configuration remain outstanding. The scaffold uses `com.day.scaffold` as its provisional namespace and application ID.

Install Eclipse Temurin **17.0.21.1+2** (matching JVM target 17) and set `JAVA_HOME` to that JDK. In Android Studio, choose the same JDK as the Gradle JDK. Install the Android SDK command-line tools, then set `ANDROID_HOME` to that SDK location. From the SDK's command-line tools directory, use `sdkmanager` to install `platforms;android-36`, `build-tools;35.0.0`, and `platform-tools`. Accept the applicable SDK licenses. Android Studio can also supply the SDK path through the ignored `local.properties` file.

From `android/`, run the checked-in Gradle wrapper:

```sh
./gradlew --version
./gradlew :app:assembleDebug :app:lintDebug :app:testDebugUnitTest
```

On Windows, substitute `gradlew.bat` for `./gradlew`. The first run needs access to the Gradle distribution, Google Maven and Maven Central. The unit-test task runs the existing authentication and meetup controller tests.

For startup verification on an API 26 or newer device or emulator, use the SDK's `adb`:

```sh
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell monkey -p com.day.scaffold -c android.intent.category.LAUNCHER 1
```

Confirm that the app launches and displays the authentication entry screen. Debug assembly uses the Android tooling's local debug signing. The build requires no production credentials.

The wrapper pins Gradle 8.13 and its distribution SHA-256. The committed wrapper JAR matches Gradle's published SHA-256 `81a82aaea5abcc8ff68b3dfcb58b3c3c429378efd98e7433460610fecd7ae45f`. See the [published checksum](https://services.gradle.org/distributions/gradle-8.13-wrapper.jar.sha256) and [Day's approved toolchain baseline](../docs/development/toolchain-baseline.md).

## Debug-only D02 withdrawal journey

The `debug` source set includes synthetic debug-only entrypoints (excluded from release builds; release `MainActivity` and launcher declarations remain unchanged):

- `com.day.scaffold/.debug.DebugD02PendingActivity`: isolated visually accepted `D02-pending` master screen.
- `com.day.scaffold/.debug.DebugD02JourneyActivity`: complete interactive synthetic journey (Discovery, no-request `Express interest`, pending request, withdrawal confirmation dialog, simulated submission, `Confirmed withdrawn`, and `Status unknown` with `Check latest status`).

Launch options (controlled simulation in memory only; no backend, authentication, persistence, or background workers; Activity recreation or process loss resets fixture state):

```sh
# Reviewer mode (top-bar "Reviewer" button opens simulation controls, session counters, and policy/palette notes)
adb shell am start -n com.day.scaffold/.debug.DebugD02JourneyActivity

# Clean-preview mode (hides reviewer button for spotless product screenshots)
adb shell am start -n com.day.scaffold/.debug.DebugD02JourneyActivity --ez clean_preview true
```

Run the portable emulator verification harness from `android/` (pass `--serial <emulator-id>`, `--adb`, `--aapt`, or `--output-dir` as needed; relies on `ANDROID_HOME` / `PATH` by default and restores font scale and accessibility settings on exit; omit `--skip-install` for provenance-verified APK runs):

```sh
python tests/run_d02_journey.py
```

Visual palette note: the accepted debug `D02-pending` master colors (`#FFFFFF` background, `#13171C` primary ink, `#49454F` secondary ink, `#B3261E` withdraw red, `#1B4EB4` active blue, `#E6E6E6` divider) differ from earlier approved visual tokens (primary `#1F4E79`, background `#F6F7F9`, text `#1B1F23`, outline `#6B7280`). No palette reconciliation or recoloring is performed here; reconciling those token sets remains an unresolved visual specification choice. See [review-evidence/d02-journey/README.md](review-evidence/d02-journey/README.md) for current provenance, verified checks, and remaining accessibility limitations.

## Connected vertical slice (Clean Architecture & MVVM)

Following [the Android role specification](../docs/agents/android.md), [Android architecture](../docs/architecture/android.md), and [the architecture dependency diagrams](../docs/architecture/diagrams.md):

- `com.day.scaffold.meetup.domain` holds framework-free models and the `MeetupRepository` port.
- `com.day.scaffold.meetup.data` implements `HttpMeetupRepository` (`java.net.HttpURLConnection` + pure-Kotlin `SimpleJsonParser`) with Bearer authentication only (`android.permission.INTERNET`, debug-only loopback cleartext config for `127.0.0.1` / `10.0.2.2`).
- `com.day.scaffold.meetup.ui` provides `MeetupController` (`StateFlow<MeetupUiState>`) and reusable light-theme Compose screens (`ConnectedMeetupApp`, `AccessBlockedScreen`) with zero debug counters, reviewer controls, credentials, or policy notes.
- `MainActivity` fails closed until live mobile verification and 18+ session onboarding are wired; `com.day.scaffold/.debug.DebugConnectedSliceActivity` (`debug` source set only) composes the connected slice against an explicitly launched local backend session.

Run JVM unit tests (`:app:testDebugUnitTest`), debug build/lint, APK metadata checks, and the connected emulator harness from `android/`:

```sh
./gradlew :app:assembleDebug :app:lintDebug :app:testDebugUnitTest
python tests/run_connected_slice.py --dsn "<disposable-postgres-dsn>"
# Or against explicit DEV_ONLY_IN_MEMORY backend when Linux Docker PostgreSQL is unavailable:
python tests/run_connected_slice.py --in-memory
```
