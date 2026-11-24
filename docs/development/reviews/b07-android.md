# B07 Android scaffold evidence

AP-007 authorized B07 from 93995706501b4f6145d71f269631338899703eb9. The Manager assembled candidate 5efd8a61d0d295f17cd9f78b438382fcce18c6f3 in the isolated feature/b07-android-scaffold worktree and kept main at the accepted baseline.

| Role | Execution identity | Ownership and outcome |
| --- | --- | --- |
| Android | /root/b06_android | Separate work/b07-app worktree. Commit 6e9e4014007667b162ff93ff014407d0c1b895b7 contains the three manifest, Activity and string resource files. |
| Infrastructure | /root/b06_infra | Separate work/b07-infra worktree. Commit 4964498f150c460c7fab52b96f1f1f3adb2aa6a5 contains ten build, wrapper and setup files. |
| Quality | /root/quality_smoke_worker | Tested the assembled candidate without changing tracked files. |
| Independent Reviewer | /root/independent_foundation_review | Reviewed the candidate and evidence read-only. Distinct from both authors and the Manager. |

Roles requested Moderate capability and used inherited agent execution. Runtime model switching and cost were not measured. Worktrees provided separate checked-out source and indexes. Each implementation commit stayed within its task allowlist.

## Executed verification

Temurin 17.0.21.1+2 matched the B06 archive SHA-256. Gradle 8.13 started from the committed wrapper, with wrapper JAR and distribution checksums matched against upstream. Google SDK platform API 36 revision 2 and Build Tools 35.0.0 matched the checksums in Google's official repository metadata. Platform Tools 37.0.3 were added during verification from the same official metadata. The SDK manager manifest fetch failed in this environment, so local setup used the verified official archives.

The first Gradle run failed applying AGP because the default Android user directory was read-only. Redirecting `ANDROID_USER_HOME` to a writable temporary directory allowed the combined retry to finish. Java HTTPS proxy and system trust store settings were scoped to verification. The logs contained an SDK platform-tools warning before that archive was available, a nonfatal analytics-directory warning, and a warning that a transitive AndroidX native library was packaged without stripping.

| Check | Executed result |
| --- | --- |
| `./gradlew --version` | Passed. Gradle 8.13, Eclipse Temurin 17.0.21.1+2. |
| `:app:dependencies --configuration debugRuntimeClasspath` | Resolved the pinned runtime graph, including Compose UI 1.11.3, Material 3 1.4.0 and Activity Compose 1.13.0. |
| `:app:assembleDebug` | Passed, including Kotlin compilation, AAR metadata validation and APK packaging. |
| `:app:testDebugUnitTest` | Reached the test task and reported `NO-SOURCE`. Zero unit tests executed. |
| `:app:lintDebug` | Passed with zero errors and four warnings. Reports flag newer Gradle and BOM versions, missing custom launcher icon and Android 12 data-extraction configuration. |
| Static and artifact checks | Passed wrapper shell syntax, XML and version checks, whitespace and frozen OpenAPI checksum. Android SDK tools confirmed the Day label, launcher, SDKs 26/36 and verified local debug v2 signing. |

The combined retry reported `BUILD SUCCESSFUL in 2m 50s` and 51 executed tasks. The local debug APK was 11,402,117 bytes. SHA-256 was `30e66666eb25b848b61d06489076d0f93840e3bcf0d69c77d1146ce649c56f12`. Its merged manifest includes only the locally defined, signature-protected AndroidX receiver permission. The source manifest requests no permissions and disables backups. Device startup, TalkBack and runtime font scaling were not exercised.

## Review disposition

The independent reviewer accepted the implementation and build evidence for the PR with no blocking findings or code corrections. The reviewer compared the launchers and wrapper with upstream, verified the build log, SDK checksums and APK signature, and checked scope and the manifest. Keep the approved Gradle and BOM pins. The launcher icon is a release-preparation item. Before sensitive persistence, review Android 12+ transfer and backup rules. The source uses `allowBackup=false`, which does not universally disable device transfers. The four lint warnings remain visible.

The [task contract](../tasks/b07-android.md) records the scope. The [Android setup guide](../../../android/README.md) records reproducible commands. Build outputs and local debug keys remain local.

Human acceptance under AP-008 was followed by a conditional merge of [PR #1](https://github.com/adityacheruku/DAY/pull/1). The fetched remote main at cddf3910d266bcc84fad3df64f2dc955540c8be6 contains the reviewed head and identical Android files.
