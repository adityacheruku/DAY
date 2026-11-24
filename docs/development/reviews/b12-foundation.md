# B12 foundation integration review

AP-012 authorizes this review. The user accepted B11 and approved an exact-head merge of [PR #5](https://github.com/adityacheruku/DAY/pull/5). GitHub reported the approved head 762272efcff76f24a357eef48105299ec5fa26eb as mergeable. The merge returned 36bcf4ba31f51700c39eb878c5451764d3691592. The fetched main contained the reviewed head and an identical tree. Acceptance is recorded on remote main at e4b6211540433c5ebc017e0baa5879b7e0540a34. Local workers tested 92cac040b4137805a9a459b0ef87d08e3767cec1, whose runtime, test and workflow files match main. The B12 branch changes review and governance documents.

Frozen OpenAPI SHA-256: `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`. Manager verified this hash and the absence of changes to Android, backend and workflows from the integrated main tree.

## Acceptance matrix

| Task | Human decision and integration on main | Evidence and remaining limit |
| --- | --- | --- |
| B06 | Accepted in AP-007. Documentation baseline 93995706501b4f6145d71f269631338899703eb9 is an ancestor of main. | [Approved tools and versions](../toolchain-baseline.md). Checks below use the accepted pins. |
| B07 | Accepted in AP-008. PR #1 merged at cddf3910d266bcc84fad3df64f2dc955540c8be6. | [Android scaffold](b07-android.md). Debug build and artifact checks cover Linux host verification. |
| B08 | Accepted in AP-009. PR #2 merged at 2f9cfec60e6e25436c21e80a7f7d66c3ae593162. | [Python scaffold](b08-backend.md). Operational health route only. |
| B09 | Accepted in AP-010. PR #3 merged at 2f9e62cec67f87614d304d058115f7cf9947da86. | [Disposable PostgreSQL harness](b09-postgres.md). Synthetic tests only. |
| B10 | Accepted in AP-011. PR #4 merged at 95dd0ef87cc7e1b1845778c4b84f7cb6e19b1840. | [Manual CI workflows](b10-ci.md). Hosted activation excluded. |
| B11 | Accepted in AP-012. PR #5 merged at 36bcf4ba31f51700c39eb878c5451764d3691592. | [Foundation checks](b11-quality.md). Contract structure and boundaries only. |
| B12 | Review authorized by AP-012. Human acceptance pending. | Local integration checks and independent review below. Documentation PR remains open. |

GitHub reported all five PRs merged. Git ancestry checks against fetched main passed for every listed revision.

## Executed integration checks

All checks ran locally. The workers used separate worktrees rooted at the verified revision. Higher review capability was requested with inherited execution. Actual model switching and costs were not measured.

| Area and execution role | Code and results |
| --- | --- |
| Android, /root/b06_android | Verified Temurin 17.0.21.1+2, Gradle 8.13, the wrapper and JDK hashes, SDK API 36 revision 2 and Build Tools 35.0.0. Offline `./gradlew --no-daemon --console=plain --offline :app:dependencies --configuration debugRuntimeClasspath` passed. `./gradlew --no-daemon --console=plain --offline :app:assembleDebug :app:lintDebug` passed in 48 seconds with 48 tasks, zero lint errors and two warnings. `python -B -m pytest -q -W error -p no:cacheprovider tests` from android/ passed three APK checks. The debug APK hash was cb1b8f22471f00b190fb66fcb7b54838a53bf43f141607699ad913a450e8ad09. Metrics initialization and native symbol stripping warnings were nonfatal. |
| Backend, /root/b10_backend | With CPython 3.12.16 and uv 0.13.9, clean `uv lock --check`, `uv sync --locked` and `uv pip check` passed for 22 packages. PyYAML and Psycopg were absent. Default pytest collected and passed 10 tests with warnings treated as errors. A live Uvicorn process on an ephemeral loopback port returned exact health JSON and HTTP 200, POST 405 and documentation or product path 404. Lifespan shutdown completed on SIGTERM and the listener closed. |
| Data, /root/b12_data plus Manager confirmation | The worker used the approved Linux amd64 image on local Docker 29.9.2 and observed five tests passing and zero harness containers after cleanup. The log wrapper exited nonzero despite successful test output, so the Manager reran the locked suite directly and confirmed exit zero. `uv lock --check --offline`, `uv sync --locked --offline --group postgres` and `uv pip check` confirmed 24 compatible packages. `python -B -m pytest -q -W error -p no:cacheprovider integration_tests` passed all five in 7.83 seconds. Exact PostgreSQL 17.12, commit, rollback, session isolation and refusal cases passed. Docker inspect showed the B09 amd64 digest. No harness containers existed before or after. |
| Quality, /root/b10_quality plus Manager confirmation | The Quality log shows two 17-test passes. The worker hit a usage limit before delivering its final report, so the Manager reran the separate quality worktree on exact CPython and uv with `uv lock --check`, `uv sync --locked --group quality` and `uv pip check`. The 23-package environment included PyYAML 6.0.3 and excluded Psycopg. Default collection still found only ten HTTP tests. Two warnings-as-errors `pytest foundation_tests` runs each passed all 17 checks. The checks cover malformed YAML, duplicate keys and IDs, path parameter and local reference errors, frozen bytes and scaffold boundaries. |
| Infrastructure, /root/b11_infra | `actionlint` 1.7.9 passed all three unchanged workflows. `bash -n` passed all eight embedded shell steps. Official tags matched the two exact action SHA pins. Verified manual trusted-main and enable gates, standard hosted runners, contents-read permission, disabled credential persistence and cache, and the PostgreSQL local Docker probe, image pin and cleanup check. GitHub reported zero Actions runs. Activation variable and policy reads returned HTTP 403. No activation or hosted dispatch occurred. |

There are 35 distinct passing test cases across the four suites (3 APK, 10 HTTP, 5 PostgreSQL, 17 foundation). The repeated runs and live HTTP smoke are separate evidence and do not inflate that total.

## Outstanding risks and debt

| Area | Known gap | When it matters |
| --- | --- | --- |
| Hosted CI | Manual main-only workflows are checked statically. Included quota and the enable flag cannot be confirmed through the integration. Hosted runner setup and Docker behavior have not been exercised. | Before hosted activation. Confirm quota or obtain explicit spending approval. |
| Android | Debug artifact checks cover launcher metadata and permissions. Device or emulator launch, TalkBack, font scaling, and lifecycle behavior remain unverified. The launcher icon and Android 12+ data extraction rules still produce lint warnings. Production application ID and signing remain deferred at D-016. | Device validation before UI acceptance. Resolve backup/data transfer rules before sensitive data and production signing before release. |
| Database | Tests use PostgreSQL 17.12 on Linux amd64, with transaction and temporary-table/session isolation. Arm64 is metadata-verified only. Forced termination or daemon loss may require the documented cleanup procedure. | Before platform expansion or introducing domain state. Domain contention and capacity invariants require separate tests. |
| Contract | Local negatives check the frozen design's structure and references. They do not exercise proposed endpoints. Release support, observability and deployment behavior remain unverified. | Before adopting a product contract or opening access. |

## Verified scope and product decisions

Verified functionality consists of the buildable Day Android scaffold, the local FastAPI health route and rejection of unsupported and absent routes, the disposable PostgreSQL harness, and opt-in foundation checks. Manual workflow configuration passed local analysis.

MVP policies approved in the [decision register](../../governance/decision-register.md) include 18+, name and age as the only public profile attributes, Google plus mandatory mobile verification and mobile OTP, and the basic meetup and interest scope. Those policies have no product implementation in the foundation.

- D-020 through D-022 block eligibility, public-age semantics, and unified authentication and recovery. Google sign-in, OTP possession and self-declared age are insufficient as adulthood proof. B02 and B03 require reviewed decisions. B04 and B05 depend on those decisions and separate authority to revise the frozen design.
- D-007 through D-014 are proposed domain rules awaiting B01 decisions. D-015, D-018 and D-019 defer catalog licensing and operations, moderation, and retention or deletion. D-023 leaves OTP provider and abuse controls open. Production infrastructure and Android release identity remain deferred at D-016 and D-017.

Recommend a separate approval for a narrow B01 decision packet on guest capacity, one-request semantics and organizer approval (D-007 through D-010). Once those rules are decided, the smallest implementation slice would be one framework-free request transition and capacity check with unit tests. It can be reviewed without public endpoints, real identities, persistence or migrations. A public product slice still depends on the eligibility, identity and replacement contract decisions. This proposal grants no implementation authority.

## Independent review

The distinct read-only reviewer /root/b12_independent accepted the B12 evidence for the documentation PR without blockers. The reviewer independently reran the 17 foundation tests, default test collection, all three APK metadata checks and actionlint. The reviewer confirmed merge ancestry and tree identity, verified the frozen checksum and source boundaries, and reconciled risks and the proposed next step against the decision register. The reviewer found the Quality worker log before its interrupted final report. The Manager corrected the attribution above and retained the duplicate clean rerun as confirmation.

AP-013 records human acceptance. [PR #6](https://github.com/adityacheruku/DAY/pull/6) merged at ef069d48e6f398f83b9a9ff21362ceebe4e87da7 after checking the exact head, target main, clean merge state and absence of blocking checks. Fetched main contained the reviewed commit and identical tree.
