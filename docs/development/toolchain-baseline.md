# Day toolchain baseline

B06 selects the following versions as of 2026-11-23 for later authorized work. The release documents and artifact metadata establish the compatibility baseline. The first scaffold builds and the disposable database test will verify it in execution.

## Android

| Component | Baseline |
| --- | --- |
| Build JDK | Eclipse Temurin 17.0.21.1+2, Java and Kotlin JVM target 17 |
| Android Gradle plugin and wrapper | AGP 8.13.2 and Gradle 8.13 |
| Kotlin | Kotlin Android plugin 2.3.21 and Compose compiler plugin 2.3.21 |
| Android SDK | Compile and target API 36, min API 26 as the scaffold default, Build Tools 35.0.0 |
| Compose | BOM 2026.06.00, UI/runtime 1.11.3, Material 3 1.4.0, Activity Compose 1.13.0 outside the BOM |

Use the explicit Kotlin Android plugin with AGP 8. AGP 9 changes Kotlin integration. Adopt it through a separate reviewed toolchain upgrade. This BOM fits compile SDK 36. The newer BOM tested in research raises the compile SDK requirement. API 26 provides native java.time and is a provisional scaffold floor. Confirm device reach before release. Reserve the production package ID and signing configuration for their own decision. Confirm physical Gradle module layout during authorized scaffold design. Preserve the logical layer boundaries. Add only the Android dependencies the authorized scaffold uses. See [Android compatibility and artifact evidence](research/b06-android.md).

## Backend and database

| When needed | Baseline |
| --- | --- |
| Python scaffold | CPython 3.12.16, uv 0.13.9, FastAPI 0.165.0 and Uvicorn 0.54.0 without optional extras |
| Validation | Pydantic 2.14.4 as a direct dependency when imported |
| Test scaffold | pytest 9.2.0 |
| In-process HTTP test | HTTPX2 2.16.2 for the resolved Starlette 1.10.0 TestClient. HTTPX 0.28.1 is a separately evaluated alternative for direct async transport. Choose one per use case and avoid an extra client without a concrete need. |
| Disposable database harness | PostgreSQL 17.12 and Psycopg binary 3.3.9, with the official Bookworm image index recorded in the infrastructure evidence |
| Future persistence and migrations | SQLAlchemy asyncio 2.1.9 when an ORM adapter needs it, Alembic 1.20.1 when migration work is authorized |

CPython 3.12.16 is the selected security patch and the 3.12 line receives security fixes through October 2028 and PostgreSQL 17 is supported until 2029-11-08. The worker resolved the Python wheels on the available CPython 3.12.14 host. Use the selected 3.12.16 runtime for scaffold verification. Validate other platforms through their own resolver and smoke test. See [backend compatibility and resolver evidence](research/b06-backend.md).

## Reproducibility and later checks

- B07 should pin the Gradle wrapper distribution and checksum, JDK build, SDK and plugin/BOM versions. Verify wrapper startup, dependency resolution and the first minimal Android build on a clean SDK host.
- B08 should use uv 0.13.9 and commit one resolved uv.lock for the exact Python runtime. Run `uv lock --check` and `uv sync --locked`. Verify import and test startup on a clean environment.
- B09 should verify the approved PostgreSQL patch artifact and platform digest before pinning it, then exercise connection, transaction boundaries and cleanup in a disposable database. Keep the deployment provider decision separate.
- B10/B11 should reproduce the approved checks with the same recorded versions. Recheck vendor patch availability and Play target requirements before relevant releases. Version updates need a recorded compatibility check and refreshed lock.

See [infrastructure support and environment evidence](research/b06-infrastructure.md) and the [B06 task contract](tasks/b06-toolchain.md).
