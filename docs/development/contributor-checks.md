# Contributor checks

The Android, Python and PostgreSQL workflows are prepared to run on pull requests when the repository owner enables `DAY_CI_ENABLED`. Until then their jobs are skipped and do not validate changes. Hosted execution requires the previously specified billing quota verification or spending approval. A pull request can change its own workflow, so the variable gate alone cannot guarantee a spending limit. Review workflow changes and establish a billing control before enabling hosted checks. No secrets or deployment permissions are used.

The Python job checks the locked environment and runs the default and foundation suites. The Android job checks the Gradle wrapper, resolves dependencies, builds the debug app, runs lint and unit tests, and checks debug APK metadata. The PostgreSQL job runs integration tests against the pinned disposable Docker image. It fails if the required isolated Docker environment is unavailable or fixture cleanup fails.

To run locally, use the pinned toolchains and commands in the [backend guide](../../backend/README.md) and [Android guide](../../android/README.md). Run the PostgreSQL suite only against the documented disposable Docker fixture. These checks do not prove device accessibility, real provider delivery or production readiness.
