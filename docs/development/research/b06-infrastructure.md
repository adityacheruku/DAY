# B06-I infrastructure toolchain research

Infrastructure worker `/root/b06_infra`, 2026-11-23. Moderate capability requested with inherited execution. The worker has no independent model-routing or cost measurement. Scope and write boundary follow the [B06 task contract](../tasks/b06-toolchain.md).

## Version baseline and compatibility evidence

| Selection | Reason and evidence |
| --- | --- |
| PostgreSQL **17.12** | Keeps the PostgreSQL 17 major in the architecture. The upstream policy listed 17.12 as its current minor release on 2026-11-23. PostgreSQL provides five years of support for each major, with 17 reaching its final release on **2029-11-08**. Adopt later 17.x security or bug-fix minors through a reviewed lock update. [Support policy and dates](https://www.postgresql.org/support/versioning/), [17.12 release notes](https://www.postgresql.org/docs/release/17.12/) |
| Local integration image **`docker.io/library/postgres:17.12-bookworm@sha256:837bed18782820fe967067cb5328b02b0d9992c1be9a37ee0c9c492cfc03af3b`** | The official image's tag API reported this multi-platform index with Linux amd64 and arm64 entries. A tag plus index digest preserves the selected release and image bytes across those platforms. The Debian variant matches the Linux/glibc assumptions of the observed backend wheel resolution. [Docker Official Image](https://hub.docker.com/_/postgres), [tag metadata](https://hub.docker.com/v2/repositories/library/postgres/tags/17.12-bookworm) |
| CPython **3.12.14** | Matches the host interpreter and [backend package resolution](b06-backend.md). The upstream 3.12 release schedule extends security fixes through October 2028. Record the exact interpreter distribution and architecture when creating each environment. During the security-only period, official source releases and redistributor binaries can have different availability. [Release](https://www.python.org/downloads/release/python-31214/), [PEP 693](https://peps.python.org/pep-0693/) |
| uv **0.13.9** | Present on the host and confirmed in PyPI release metadata. Use one project lock and this exact tool version for the later backend scaffold. Local help confirms that `uv lock --check` checks that the lock is up to date, and `uv sync --locked` enforces it during environment setup. The Backend worker used pip for a wheel-only metadata dry run. A real uv lock and sync are future scaffold checks. [uv release metadata](https://pypi.org/pypi/uv/0.13.9/json), [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/) |

The image API reports amd64 manifest `sha256:8d174ddfb292f26b6ec8d97f55d944ccab547fa8bfe9e4fd3c24afdc819ee423` and arm64 manifest `sha256:783f838eb1cd91c8371dca3569c21c4eed2df03e18fbc430240ab36a5e030e9e`. This is metadata evidence. Image pull, startup, SQL connectivity and PostgreSQL adapter tests remain future checks.

The final toolchain baseline selects CPython 3.12.16 after independent review identified a newer security patch. The table above records the original worker candidate and the local probes below still refer to 3.12.14. [Final patch release](https://www.python.org/downloads/release/python-31216/)

## Local availability observed

| Probe | Result |
| --- | --- |
| Kernel and machine architecture | Linux 6.18.57, x86_64 |
| `git version` | 2.56.1 |
| `python3 --version` and `python3 -m pip --version` | CPython 3.12.14, pip 26.2.2 |
| `uv --version` | 0.13.9 |
| `java -version` | Debian OpenJDK 21.0.13, distinct from Android's selected JDK 17 |
| `docker --version` | CLI 29.9.2. Daemon availability and container execution were outside this probe. |
| `command -v psql pg_config postgres gradle sdkmanager` and SDK environment | None of those executables found on PATH. `ANDROID_HOME` and `ANDROID_SDK_ROOT` were unset. |

## Reproducible setup checks for separately authorized work

- In B08, lock the selected backend direct and transitive dependencies together in one `uv.lock` using the selected uv and Python versions. Check the lock and sync it in a clean environment. Record installer provenance and test wheel selection for each additional host actually supported. Use the existing pytest ecosystem and chosen HTTP transport only where tests need them.
- In B09, inspect the pinned index and target platform, pull and start the disposable image, verify its server version and run lifecycle, cleanup and transaction tests through the selected driver. Use synthetic fixtures and separate test credentials. Refresh all environments on a reviewed PG patch bump. Keep the deployment image and provider as separate future decisions.
- In B10–B11, have CI verify the pinned interpreter, lock and image before running the approved checks. Reuse the build wrappers and lockfiles from the corresponding scaffold. Defer additional package managers, test container libraries, CI services and infrastructure tooling until a concrete authorized task needs them.

The worker read the official PostgreSQL support/release pages, Docker tag API, Python release page, uv package metadata and local version/help output. The uv documentation endpoint returned 403 to this workspace, so version-specific CLI behavior is backed by local help. This work produced documentation only.
