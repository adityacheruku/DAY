# Active execution contract — Auth, onboarding, recovery, and meetup connection

- **Authority & baseline:** User-authorized implementation batch (2026-11-29) and auth blockers resolution (2026-12-02) on isolated draft PR #22 branch `implement/auth-onboarding` from verified `main` (`39691b976f3a6fa899686e4fa19dc0533c33b031`, starting remote head `ea81e073c709c47ff3a9f80ab7c58a3f9265d437`, PR #21 accepted/merged). All B01 persistence, concurrency, and Android unresolved-withdrawal safety behavior is preserved. Exercised using fake providers, synthetic accounts, and local test configuration only.
- **Approved product decisions recorded in this batch:**
  1. Initial access requires mandatory verified mobile + 18+ self-declaration (`declared adulthood`, not externally verified adulthood); mandatory external ID/selfie checks remain deferred. Launch phone OTP defaults to WhatsApp (`default_otp_channel = "whatsapp"`, `sms_fallback_enabled = False`); required phone verification cannot be disabled.
  2. Before meetup access, each account must establish a backup factor: linked Google OR acknowledged recovery codes. New-device sign-in requires backup verification; WhatsApp/SMS OTP alone is insufficient.
  3. Private DOB is retained while the account exists solely to calculate displayed age, with restricted access, a manual-review correction route (`/auth/v1/account/dob-correction-request`) capped at once per 30 days (`dob_correction_cooldown_days = 30`), and deletion through account deletion (`/auth/v1/account/delete`). DOB is excluded from public responses and logs.
  4. Confirmed under-18 DOB corrections mark `accounts.age_restricted = true`, block upward minor-to-18+ corrections by default (`upward_age_correction_blocked`), transactionally resolve active meetups/requests under `accounts -> plans -> join_requests`, block meetup routes (`403 age_restricted`) while keeping `/auth/v1/account/status`, DOB correction, and account deletion accessible, and show hosts/requesters as `"Unavailable"` (`organizer_age = null`).
  5. Public profile remains `name + calculated age` only (or omitted/`"Unavailable"` when restricted), with no verification badge.
  6. No silent account merging, automatic recycled-number reassignment, or unauthenticated support/review bypass.
  7. Minimalist light-theme UI (`#FFFFFF`, `#13171C`, `#49454F`, `#B3261E`, `#1B4EB4`, `#E6E6E6`), Roboto (`FontFamily.SansSerif`), accessible scaling (`100%` and `200%`).
- **Configured dev/test policy defaults & production prerequisites (fail closed when unconfigured):**
  - Backend dev server (`DEV_AUTH_POLICY`) explicitly configures: `otp_length = 6`, `otp_ttl_seconds = 600`, `otp_max_attempts = 3`, `otp_max_dispatch_per_window = 3`, `otp_max_attempt_per_window = 10`, `otp_rate_window_seconds = 3600`, `otp_resend_cooldown_seconds = 45`, `otp_max_sends_per_challenge = 4`, `otp_max_dispatch_per_ip_window = 20`, `otp_max_dispatch_per_device_window = 10`, `session_ttl_days = 90`, `nonce_ttl_seconds = 300`, `dob_correction_cooldown_days = 30`, `dob_review_note_retention_days = 90`, `default_otp_channel = "whatsapp"`, `sms_fallback_enabled = False`.
  - Unverified / external launch prerequisites (do NOT cite unverified plan estimates as verified): Meta WhatsApp Business / Cloud API verification, template approval, webhook/status handling, India DND/TRAI/DPDPA legal compliance, live SMS fallback provider selection, Google OAuth Web/Android client IDs & Credential Manager verification on Play Services, `TrustedProxyConfig`, `otp_hmac_keys` KMS rotation/secrets, and operational human reviewer provisioning remain deferred and fail closed in production.

## Scope and file manifest

### Backend
- `backend/migrations/0002_auth_accounts.sql`, `0003_auth_blockers.sql` — Additive PostgreSQL DDLs (`0001` & `0002` untouched!) adding accounts, `age_restricted`, `uq_otp_active_binding` (`(phone_hash, purpose, account_id) NULLS NOT DISTINCT`), `otp_dispatches`, `otp_abuse_limits`, `reviewer_accounts`, `reviewer_sessions`, `dob_review_audit_events`, and DOB correction review columns.
- `backend/day_backend/domain/auth_core.py` — Pure age/DOB boundary evaluator (`evaluate_age_declaration`), unbiased length-prefixed HMAC-SHA256 `derive_otp_code`, key-versioned `hash_otp`/`verify_otp` (`KEY_RETIRED`), E.164 normalization, CSPRNG recovery-code generation.
- `backend/day_backend/application/auth_ports.py`, `auth_services.py`, `review_services.py` — Framework-free ports (`OtpProvider`, `GoogleTokenVerifier`, `AuthUnitOfWork`), `AuthService` (same-challenge WhatsApp-first OTP resend, cooldown & phone/device/IP budgets, post-commit dispatch/compensation, key-versioned verification, JWKS Google sub-only linking/backup, 30-day DOB correction cap, under-18 meetup resolution), and `DobReviewService` (server-side reviewer auth + audited DOB review queue/decision/note-purge).
- `backend/day_backend/adapters/auth_providers.py`, `postgres/auth_repository.py`, `postgres/repository.py` — `TrustedProxyConfig`/`extract_client_ip`, `JwksGoogleTokenVerifier` (`pyjwt[crypto]==2.10.1`), `MetaWhatsAppCloudOtpProvider`, and transactional Postgres repositories (`accounts -> plans -> join_requests`, advisory OTP binding lock, atomic `mark_otp_used`).
- `backend/day_backend/transport/auth.py`, `auth_schemas.py`, `auth_app.py`, `review_app.py`, `app.py` — Fail-closed `SessionAccessBoundary` (`403 age_restricted`), `/auth/v1/*`, `/review/v1/*` (no client review UI), nullable `organizer_age`/`requester_age` (`"Unavailable"` + `None`), `docs/api/auth-onboarding-openapi.yaml`, `docs/api/review-openapi.yaml`, and `docs/api/b01-connected-slice-openapi.yaml`.
- `backend/dev_slice_server.py` — Explicit dev-only server wiring `FakeOtpProvider` (delay/reorder/reject/ambiguous test hooks), `DevGoogleTokenVerifier`, `DEV_AUTH_POLICY`, `/review/v1/*`, and `/dev-only/*` (isolated from production routers).
- `backend/tests/test_auth_onboarding.py`, `backend/tests/test_auth_blockers.py`, `backend/foundation_tests/test_review_contract_yaml.py`, `backend/integration_tests/b01/test_auth_postgres.py`, `backend/integration_tests/b01/test_migrations.py` — Unit, transport, boundary/OpenAPI, and PostgreSQL 17.4 concurrency suites.

### Android
- `android/app/src/main/kotlin/com/day/scaffold/auth/` (`domain/AuthDomain.kt`, `data/HttpAuthRepository.kt`, `data/EncryptedSessionStore.kt`, `data/CredentialManagerGoogleSignInProvider.kt`, `data/SavedStatePendingSessionRetention.kt`, `ui/AuthController.kt`, `ui/AuthScreens.kt`) — Onboarding, WhatsApp OTP messaging & resend cooldown, `CredentialManagerGoogleSignInProvider` (`androidx.credentials:1.5.0`, fail-closed unconfigured), `SavedStatePendingSessionRetention` + `authEpoch` + Retry/Discard storage recovery (`PR22-R8`), `AgeRestrictedScreen`, and `DOBCorrectionRequestScreen` status/outcome card.
- `android/app/src/main/kotlin/com/day/scaffold/meetup/` & `MainActivity.kt`, `DebugConnectedSliceActivity.kt` — Nullable `organizerAge` (`"Unavailable"` / omitted), `AccessGateReason.AGE_RESTRICTED` handling, `SavedStateHandle` wiring, and `main` / `debug` Google Sign-In wiring.
- `android/app/src/test/kotlin/com/day/scaffold/auth/AuthControllerTest.kt`, `MeetupControllerTest.kt` — JVM tests (`9` auth tests + `10` meetup tests covering `PR22-R8`, Credential Manager fail-closed guard, WhatsApp channel, `AGE_RESTRICTED`, and nullable `organizer_age`).

### Executable acceptance criteria
1. Backend unit/transport: `uv run --locked python -m pytest -W error` passes all existing B01 tests + new auth/onboarding tests.
2. Foundation/OpenAPI: `uv run --locked --group quality python -m pytest -W error foundation_tests/` passes; `docs/api/openapi.yaml` git blob SHA-256 remains `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b` and `b01-connected-slice-openapi.yaml` + `auth-onboarding-openapi.yaml` match their respective FastAPI schemas.
3. PostgreSQL 17 integration: `integration_tests/` passes against local PostgreSQL 17.4 (`0001` + `0002` migrations, persistence, collisions, session/rate-limit/recovery invariants).
4. Android build, lint, unit tests, and APK permission check pass (`:app:assembleDebug :app:assembleRelease :app:lintDebug :app:lintRelease :app:testDebugUnitTest`, `test_scaffold_apk.py`).
5. Connected emulator journey against FastAPI + disposable PostgreSQL 17.4 demonstrates `DOB + 18+ declaration -> phone OTP -> backup setup -> Discover -> interest -> withdrawal`, plus 200% font scale and TalkBack hierarchy checks on new auth screens.

### PR #22 Codex Cloud corrections (`PR22-R1`–`PR22-R8` following `d038c6fd2ac8113d5236b4b8b52bd0fb0ce05b7567`, and re-review round following `727120e51f478df5b1254cda2f1e02ce02b320c0`)

| Finding | Correction & Coverage |
| --- | --- |
| `PR22-R1` | Revoke prior `onboarding` sessions when issuing another `onboarding` session or completing backup; serialize onboarding phone verification under an `accounts` row `FOR UPDATE` lock (`find_account_by_id_for_update`) paired with a conditional update (`set_account_verified_phone_if_unverified`: `WHERE phone_hash IS NULL AND phone_verified_at IS NULL`) raising `AuthStateConflictError` (`409 phone_already_verified`) on concurrent phone replacement (`auth_services.py`, `auth_repository.py`, `auth_app.py`, `test_auth_postgres.py`). |
| `PR22-R2` | Bind every async list, detail, mutation, status check, and silent refresh in `MeetupController.kt` to a monotonic `accountEpoch` under `orderLock` incremented on account switch (`setAuthenticatedAccount`) and sign-out (`resetForSignedOutAccount`), discarding prior-account callbacks (`MeetupControllerTest.kt`). |
| `PR22-R3` | Reconcile and enforce legacy unscoped `planId::requestId` unresolved-withdrawal keys alongside `accountId::planId::requestId` on reload and withdrawal confirmation, clearing both keys cleanly once terminal (`WITHDRAWN`/`DECLINED`) (`MeetupController.kt`, `MeetupControllerTest.kt`). |
| `PR22-R4` | Coordinate `delete_account_and_resolve_meetups` and `MeetupParticipationService.create_interest` using global lock order `accounts -> plans (ORDER BY id) -> join_requests` with `lock_active_account(actor_id)` (`FOR SHARE`) and `require_active_account=actor.account_backed` (`SessionAccessBoundary` sets `account_backed=True`); re-evaluate DB `clock_timestamp()` (`read_clock()`) after plan locks are acquired so meetups starting mid-wait stay `active` (`ports.py`, `repository.py`, `services.py`, `auth_repository.py`, `auth_services.py`, `test_auth_postgres.py`). |
| `PR22-R5` | Replace `uq_recovery_code_sets_active` with separate partial unique indexes `uq_recovery_sets_one_active` and `uq_recovery_sets_one_pending` (`0002_auth_accounts.sql`); preserve the working acknowledged set during regeneration (`supersede_unacknowledged_recovery_sets`); lock `accounts` (`find_account_by_id_for_update`) + pending set (`find_recovery_set_by_id_for_update`), verify `acknowledge_recovery_set` returns `True` else raise `AuthStateConflictError` to roll back supersession cleanly (`auth_services.py`, `auth_repository.py`, `test_auth_postgres.py`). |
| `PR22-R6` | Remove hardcoded OTP/session policy defaults from `AuthService` / `auth_core.py`; require explicit `AuthPolicyConfig` (`policy: AuthPolicyConfig | None = None`, failing closed with `503 authentication_unavailable` when unconfigured), add explicit `otp_rate_window_seconds` on `AuthPolicyConfig`, and propagate `otp_length` in `OtpDispatchResponse` -> `OtpDispatchOutcome` -> `AuthUiState.otpLength` so Android supports any configured 4–10 digit OTP (`auth_services.py`, `auth_schemas.py`, `auth-onboarding-openapi.yaml`, `AuthDomain.kt`, `HttpAuthRepository.kt`, `AuthController.kt`, `AuthScreens.kt`, `test_auth_onboarding.py`, `AuthControllerTest.kt`). |
| `PR22-R7` | Coordinate sign-out across `MainActivity.kt` / `DebugConnectedSliceActivity.kt`, `AuthController.kt`, and `MeetupController.kt` via recoverable `AuthStage.SIGNING_OUT` (`SigningOutScreen`: `"Retry sign out"`, `"Sign out this device anyway"`, `"Return"`), clearing local credentials and calling `meetupController.resetForSignedOutAccount()` only upon logout completion/force-local-sign-out instead of dropping state on failed HTTP `logout()` (`AuthScreens.kt`, `AuthControllerTest.kt`). |
| `PR22-R8` | Catch `EncryptedSharedPreferences` initialization/read failures via non-throwing `LazyPrefsHolder` / `SessionReadResult` (`Loaded` / `Failed`) without crashing; retain `pendingSession` in-process on `AuthFailure.LocalStorageFailure` and expose `retrySavePendingSession()` (`"Retry saving session"`) on the `Save session` screen so one-time recovery codes or phone-replacement tokens are not discarded (`EncryptedSessionStore.kt`, `AuthController.kt`, `AuthScreens.kt`, `AuthDomain.kt`, `AuthControllerTest.kt`). |
| `PR22-C1` | Two-phase OTP dispatch: commit the OTP challenge in DB TX #1, release all DB locks, then call `SmsProvider.send_otp` outside any transaction; compensate-invalidate uncommitted delivery on deterministic `SmsUnavailableError` / `SmsRateLimitedError` (`invalidate_otp_challenge_by_id`), while keeping the committed challenge intact until expiry/resend on ambiguous `SmsDispatchError` (`auth_services.py`, `auth_ports.py`, `auth_repository.py`, `test_auth_onboarding.py`). |

### Verification evidence (implementer-executed, 2026-12-02)
- **Backend unit & transport (`uv 0.13.9`, CPython `3.12.16`):** `uv run --locked python -m pytest -W error -q` -> **611 passed in 9.33s** (unit, transport, `FakeOtpProvider` delay/reorder/ambiguous/reject, key rotation, JWKS Google sub-only verification, `TrustedProxyConfig`, `DobReviewService` + `/review/v1/*`, 30-day cap, under-18 restriction, and audit logging).
- **Foundation & OpenAPI contracts:** `uv run --locked --group quality python -m pytest -W error foundation_tests/test_boundaries.py foundation_tests/test_slice_contract_yaml.py foundation_tests/test_auth_contract_yaml.py foundation_tests/test_review_contract_yaml.py -q` -> **7 passed in 1.75s**. Frozen `HEAD:docs/api/openapi.yaml` git LF blob SHA-256 verified unchanged: `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b` (Windows working-tree `test_contract.py` observes CRLF checkout under `core.autocrlf=true`).
- **PostgreSQL 17.4 integration & concurrency suite:** Executed `integration_tests/b01` against a disposable local PostgreSQL 17.4 cluster via `run_pg17_integration.py` (Docker `/var/run/docker.sock` unavailable on Windows host) -> **16 passed in 28.51s** (`0001`–`0003` migrations, concurrent same-challenge OTP resend & `PR22-C3` expiry tests, concurrent 30-day DOB correction cap & transactional under-18 meetup resolution under `accounts -> plans -> join_requests`).
- **Android build, lint, unit tests, and APK check:** `./gradlew.bat :app:assembleDebug :app:assembleRelease :app:lintDebug :app:lintRelease :app:testDebugUnitTest :app:testReleaseUnitTest --no-daemon` -> **BUILD SUCCESSFUL in 3m 28s** (`111` tasks, 0 lint errors; `AuthControllerTest` `9/9` passed and `MeetupControllerTest` `10/10` passed in both `testDebugUnitTest` and `testReleaseUnitTest`); `pytest -W error ..\android\tests\test_scaffold_apk.py -v` -> **3 passed in 0.16s** (`INTERNET` + receiver permission only; biometric permissions removed). Debug APK SHA-256: `709FA4500C88B20B079914161B277892CE3468B20781C75DCC823D36BD63BE15`; Release APK SHA-256: `00583F03A68C2CE9ED6A270136427765420398E1E03F16AB2F4C23530F5F3D21`.
- **Historical pre-blocker emulator run (prior commit):** Prior `run_auth_onboarding.py` run before the 2026-12-02 blocker edits is **not** current runtime evidence for the final edits (`adb devices` currently empty; no live emulator/device attached).
- **Known limits / unverified gates:** Independent Codex Cloud re-review of the new `implement/auth-onboarding` commit is pending; live Meta WhatsApp Cloud delivery, SMS fallback provider, real Google OAuth client IDs + Credential Manager Play Services runtime flow, `AuthPolicyConfig`/KMS secret injection, live `MainActivity` backend URL, operational DOB reviewer provisioning, legal/privacy sign-off, manual TalkBack traversal/announcements, and post-blocker 100%/200% device scaling remain unconfigured or unverified.

---

# Active execution contract — B01 connected vertical slice

- **Authority & lineage:** User-authorized connected vertical slice batch (2026-11-28) on isolated branch `implement/b01-connected-slice`, branched directly from preserved closed/unmerged PR #20 head `f1cf60117df5b9beb6f6e9c6029441dfea4a685d` (main baseline `86a5fa04c5158068b5ad2169072fec504879dcc9`). Preserves PR #20 ancestry (`implement/b01-persistence-service` remains closed/unmerged) and reuses its inherited persistence implementation + `PR20-R1`–`R4` corrections without treating correction logs as independent acceptance.
- **Finding status and remaining coordinator answers:**
  - The inherited partial Cloud finding is **PR20-R1**, carried as **PR21-R4**: SQLSTATE `40003` uncertainty handling is now verified. This resolves the identified technical finding, not human acceptance or merge authority.
  - Phone-only recovery rule and private DOB retention duration: **pending coordinator answer** (no DOB storage column/table is added in this slice).
  - Live SMS provider selection/activation remains separate; local dev/test substitutes do not establish real mobile verification or launch readiness.
- **Product decisions applied in this slice:**
  - Initial access requires verified mobile + 18+ declaration (`declaration is not verified adulthood`); mandatory external ID/selfie verification deferred; public profile displays name + age only (`verification_state` stays private).
  - Verification uncertainty stays unresolved (never fraud proof), providing correction/retry and appeal path (`verification_uncertain`).
  - Accepted minimalist light-theme palette (`#FFFFFF`, `#13171C`, `#49454F`, `#B3261E`, `#1B4EB4`, `#E6E6E6`), Roboto (`FontFamily.SansSerif`), accessible text scaling (`100%` and `200%`), no annual age reminders, no silent merge/auto-reassignment.

## Connected-slice file manifest

### Backend additions & updates
- `backend/day_backend/application/models.py`, `ports.py`, `services.py` — Add `list_meetups_for_actor` and `get_meetup_detail_for_actor` (read-only plan discovery + requester-own status without peer roster leakage).
- `backend/day_backend/adapters/postgres/repository.py` — Implement `list_plans`, `list_approved_counts`, `list_requests_for_requester`, and classify `57P01`/`57P02` + `08xxx`/null SQLSTATEs as uncertain at `COMMIT`.
- `backend/day_backend/transport/__init__.py`, `auth.py`, `fixtures.py`, `schemas.py`, `app.py` — Small FastAPI transport (`create_slice_app`) over `MeetupParticipationService`, fail-closed `AccessBoundary` (no caller actor headers or login bypasses), dev-only fixture metadata/catalog labels, and ADR-0006 `If-Plan-Version` enforcement; preserves `day_backend/main.py` (`/healthz`) and `tests/test_scaffold.py`.
- `backend/dev_slice_server.py` — Explicit dev/test local ASGI server composition with signed opaque dev bearer tokens and optional dev-only fixture routes.
- `backend/tests/test_slice_contract_and_transport.py`, `backend/foundation_tests/test_slice_contract_yaml.py` — Tests covering strict transport inputs (`capacity`, bounded `If-Plan-Version`), full schema/parameter/security/body contract validation against `docs/api/b01-connected-slice-openapi.yaml`, fail-closed missing auth, incomplete/uncertain onboarding access gates, full/closed/stale/inaccessible/uncertain mappings, organizer approval/decline/resize/cancel, and zero private roster leakage.
- `backend/integration_tests/b01/test_transport_postgres.py` — End-to-end FastAPI transport + `PostgresMeetupUnitOfWork` PostgreSQL 17.12 integration test (when Linux Docker `/var/run/docker.sock` is available).
- `docs/api/b01-connected-slice-openapi.yaml` — Explicit connected-slice OpenAPI 3.1 contract (separate from frozen historical `docs/api/openapi.yaml`).

### Android additions & updates
- `android/app/build.gradle.kts` — Add test-only `testImplementation("junit:junit:4.13.2")` for `:app:testDebugUnitTest`; runtime dependencies unchanged.
- `android/app/src/main/AndroidManifest.xml`, `android/app/src/debug/AndroidManifest.xml`, `android/app/src/debug/res/xml/network_security_config.xml` — Declare `android.permission.INTERNET`, debug-only loopback cleartext (`127.0.0.1` / `10.0.2.2`), and `DebugConnectedSliceActivity`.
- `android/app/src/main/kotlin/com/day/scaffold/MainActivity.kt` — Preserves fail-closed release entry screen (no hardcoded dev tokens or login bypass).
- `android/app/src/main/kotlin/com/day/scaffold/meetup/` (`domain/MeetupDomain.kt`, `data/SimpleJson.kt`, `data/HttpMeetupRepository.kt`, `data/SharedPrefsUnresolvedWithdrawalStore.kt`, `ui/MeetupTheme.kt`, `ui/MeetupController.kt`, `ui/MeetupScreens.kt`) — Reusable light-theme Compose UI, strict-validated JSON/HTTP repository preserving post-dispatch uncertainty, SharedPreferences unresolved-withdrawal guard, monotonic response/access ordering, and MVVM controller (Discover, Details, Express interest, Pending, Withdrawal confirmation, Unknown result + `"Check latest status"`, Confirmed withdrawn, My activity, Name+age Profile, zero reviewer counters/policy notes).
- `android/app/src/debug/kotlin/com/day/scaffold/debug/DebugConnectedSliceActivity.kt` — Debug-only composition wiring explicit dev session base URL/bearer token and durable `SharedPrefsUnresolvedWithdrawalStore` across restarts.
- `android/app/src/test/kotlin/com/day/scaffold/meetup/MeetupControllerTest.kt` — JVM unit tests against an in-process `HttpServer` exercising loading, empty, offline, unauthorized, uncertain appeal, full, closed, stale, restart-persisted unresolved guard + delayed commit clearing (`PR21-R1`), response/access ordering (`PR21-R2`), and malformed `{}` payload handling (`PR21-R3`).
- `android/tests/test_scaffold_apk.py`, `android/tests/run_connected_slice.py`, `android/review-evidence/connected-slice/` — Least-privilege APK checks (`INTERNET` + receiver permission only) and repeatable connected Android + FastAPI emulator journey harness + evidence.

### Documentation paths
- `TASK_SPEC.md`, `backend/README.md`, `android/README.md`, `docs/data/b01-meetup-persistence.md` (strictly scoped updates).

## Codex follow-up checkpoint — 2026-11-29

- **Authority and ownership:** Human authorized scoped improvements and a normal push to this same PR after reviewing the correction handoff. Codex was the sole writer in isolated worktree `/workspace/day-pr21-corrections`; distinct read-only backend and Android reviewers inspected the actual patches and found no remaining actionable findings. No merge, readiness change, provider, spending, hosted CI or deployment authority is inferred.
- **Refs and recovery:** Main remains `86a5fa04c5158068b5ad2169072fec504879dcc9`; preserved PR #20 ancestor `f1cf60117df5b9beb6f6e9c6029441dfea4a685d`; submitted correction parent `8a484fb2f239c27dc6c703e2a106b67f1791cc4f`; reviewed follow-up executable commit `50bece62aa27c3311ab313b02332bf1afbc7df70`. This checkpoint changes documentation only after that source revision. PR #21 remains draft/unmerged, pending human acceptance.
- **Remaining corrections completed:** R1 now requires a successful synchronous SharedPreferences guard commit before dispatch; failure produces a controlled no-send message and zero withdrawal calls. Redundant post-dispatch guard writes were removed, so later storage failure cannot break uncertainty handling. R6 and Android parsing now preserve PostgreSQL signed-bigint versions rather than introducing a 32-bit limit. R2/R3/R4/R5/R7 corrections remain intact; all seven findings are technically closed within this batch.
- **Observed RED/GREEN:** Matching version `2147483648` initially returned HTTP 400; its resize/cancel regression now passes. Two new JVM regressions initially failed (unhandled guard-save failure and rejected bigint payload); the final suite passes. The final guard regression uses the actual SharedPreferences adapter with a false-returning `commit()`, asserting no withdrawal dispatch. The delayed-commit/restart case asserts one guard write and no resend.
- **Codex-executed backend checks:** CPython `3.12.16`, uv `0.13.9`; `uv lock --check`, `uv sync --locked --group postgres --group quality`; `uv run --locked python -m pytest -W error`: **595 passed**; full `foundation_tests` with quality group: **18 passed**; full pinned disposable PostgreSQL `integration_tests` with postgres group: **17 passed**, repeated after the backend parser fix. Warnings treated as errors. Frozen working-tree and Git-blob OpenAPI hashes match; converting LF to CRLF reproduces the earlier Windows `86b6a642...` hash rather than a source change.
- **Live PostgreSQL evidence:** Three separate focused concurrency sessions on `8a484fb` passed **4 tests each**; their service/adapter/domain/migration/concurrency-test paths remain unchanged by the follow-up. The disposable demo and real loopback HTTP journey, including backend process restart against the same database, verified committed withdrawn state/version/occupancy through fresh connections. Additional probes verified concurrent migration runners, transactional DDL/ledger rollback, confirmed COMMIT rejection versus lost acknowledgments and `40003` uncertainty. These supplemental probes ran on the correction parent; the subsequent full integration rerun covers the final backend fix. Five explicitly created disposable databases were dropped and owned containers removed; no production/external database was used and no DSN values are recorded here.
- **Android checks on final executable source:** Temurin `17.0.21.1+2`, Gradle `8.13`, API `36`, Build Tools `35.0.0`; debug/release assembly and lint passed with **0 errors, 15 debug / 10 release warnings**. Actual JVM tests: **8 debug + 8 release passed**; Java `NO-SOURCE` compilation tasks are not tests. APK checks: **3 passed**; connected-harness self-test passed. Release manifest/DEX checks exclude debug activities, dev-session configuration and dev-token markers. Debug APK SHA-256 `1c6b67962187527020b235b452149ae5b244372a9dff10670a8c0156e8945baf`; release APK SHA-256 `bb829448c86ccac28e35cc8cbefac4d862561a55371e83e04f7aa9db175e1b7b`.
- **Limits and gates:** No emulator or `/dev/kvm` is available in Cloud, so the full PostgreSQL-backed device journey, TalkBack traversal/focus/speech and device storage-failure behavior remain unverified. Earlier emulator screenshots/reports are implementer artifacts in DEV_ONLY_IN_MEMORY mode, not execution of this final source. Live authentication/SMS, phone recovery, private DOB retention, spending and deployment remain outside this batch. Frozen OpenAPI stays `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`; no dependency or unrelated product changes in the follow-up.

## Post-PR21 final executable validation — 2026-11-29 (`50bece6` / `b49982f`)

- **Reviewed source:** Built `:app:assembleDebug` cleanly from final executable source `50bece62aa27c3311ab313b02332bf1afbc7df70` (checkpoint `b49982f4ec51fbe986c77eda61cb270ea9c20bef`, zero executable changes). Debug APK SHA-256: `6be0d747f75f704d5002429d2d3fdb38f23009c12942819e7448d6dc1f92d23f`.
- **Target device & provenance:** `emulator-5554` (`Google sdk_gphone64_x86_64`, Android 13 / API 33, `x86_64`, `420dpi`, `1080x2400`), `adb install -r` streamed install (`versionCode=1 minSdk=26 targetSdk=36`, `lastUpdateTime=2026-11-29 12:23:08`). Connected physical device `4PCMIJYXCYLRTS9P` remained `unauthorized` over ADB and was untouched.
- **End-to-end Android -> FastAPI -> disposable PostgreSQL 17.4:** Ran `dev_slice_server.py --dsn` against an isolated ephemeral local PostgreSQL 17.4 cluster (`initdb` + `pg_ctl` on an ephemeral localhost port; stopped and deleted after validation) over `adb reverse` + loopback fault proxy.
  - Verified express interest (`the-glass-comet`, `silent-atlas`, `paper-harbour`), organizer HTTP approve (`silent-atlas`), pre-confirmation dismissal sending `0` withdraw calls, 200% font scale layout & non-overlapping confirmation dialog buttons (`Keep request` `[173,1494][907,1622]`, `Withdraw request` `[173,1648][907,1776]`), confirmed withdrawal, and `am force-stop` restart reload from PostgreSQL 17.4.
  - Exercised uncertain withdrawal via TCP fault injection (`paper-harbour` dropped before backend -> `Status unknown`; `am force-stop` restart -> reloads `pending` while `SharedPrefsUnresolvedWithdrawalStore` preserves `"Withdrawal unresolved"` and blocks re-withdrawal; `"Check latest status"` returns `pending` without clearing guard or dispatching duplicate `/withdraw`). Also verified lost-ack withdrawal commit on `silent-atlas` (`Withdrawn` committed in PostgreSQL 17.4).
  - Stopped FastAPI #1, started FastAPI #2 against the same disposable PostgreSQL 17.4 cluster, and confirmed PostgreSQL rows (`the-glass-comet|3|withdrawn`, `silent-atlas|4|withdrawn`, `paper-harbour|2|pending`) and Android reloaded states remained intact across backend restart.
- **TalkBack observed vs. unverified:** Observed `TalkBackService` bound (`FEEDBACK_SPOKEN, FEEDBACK_HAPTIC, FEEDBACK_AUDIBLE`), `TextToSpeech` connected to `com.google.android.tts`, and modal `Dialog` isolation (`AccessibilityWindowInfo` window `id=290`, `[120,886][960,1582]`, focused/active with underlying Activity excluded). `touch_exploration_enabled` remained `0` (`Accessibility Focused Window Id = -1`), so actual TalkBack swipe reading order, modal focus containment under navigation, focus return on dismissal, and spoken live-region announcements remain unverified at runtime.

## Earlier implementation reports — correction parent `8a484fb` (historical)

These reports precede the Codex follow-up above and do not establish execution or acceptance of its executable changes.
- **PR #21 review remediation (`PR21-R1`–`PR21-R7`)**: Addressed atop preserved head `de8ea69d6622b2c20421e25f3c389ad422ce8c8c` without rewriting history — durable `SharedPrefsUnresolvedWithdrawalStore` + monotonic controller sequence/version/access ordering (`MeetupController`), strict JSON structure/type/enum validation & post-dispatch uncertainty (`HttpMeetupRepository`), `40003` `statement_completion_unknown` uncertain-commit preservation (`repository.py`), `StrictInt` capacity validation (`schemas.py`), bounded 10-digit ASCII `If-Plan-Version` parsing (`app.py`), and complete OpenAPI 3.1 schema/parameter/security/body contract + validation (`b01-connected-slice-openapi.yaml`, `test_slice_contract_yaml.py`, `test_slice_contract_and_transport.py`).
- **Android build, lint, and JVM unit tests** (`./gradlew.bat :app:assembleDebug :app:assembleRelease :app:lintDebug :app:lintRelease :app:testDebugUnitTest`): `BUILD SUCCESSFUL` (`106 actionable tasks`, `6` JVM unit tests passing in `MeetupControllerTest`).
- **APK permission & boundary tests** (`pytest -W error ../android/tests/test_scaffold_apk.py`): `3 passed`.
- **Connected emulator journey** (`python ../android/tests/run_connected_slice.py --self-test-only` and `--in-memory --serial emulator-5554`, APK SHA-256 `828fcec699807df7b41df8f9032e11fcd391cd157ad9daa627f9787f45d5bb2d`): `SELF_TEST_PASSED`, `CONNECTED_SLICE_EMULATOR_PASSED` against `DEV_ONLY_IN_MEMORY` `dev_slice_server.py`, including post-`force-stop` unresolved-withdrawal guard persistence on `Paper Harbour`. Visually inspected PNGs under `android/review-evidence/connected-slice/`. TalkBack service activation verified; spoken output, earcons, traversal order, and keyboard focus remain unverified.
- **Backend unit + transport contract tests** (`uv run --locked python -m pytest -W error`): `594 passed`.
- **Architecture boundary & OpenAPI YAML checks** (`uv run --locked --group quality python -m pytest -W error foundation_tests/test_boundaries.py foundation_tests/test_slice_contract_yaml.py`): `5 passed`. Frozen `HEAD:docs/api/openapi.yaml` git blob SHA-256 remains `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b` (Windows `core.autocrlf=true` working-tree checkout still causes `test_frozen_contract_bytes_and_structure` to fail locally while git blob matches byte-for-byte).
- **PostgreSQL 17.12 integration suite** (`uv run --locked --group postgres python -m pytest -W error integration_tests/b01`): **Blocked** (`12 errors`: `Local Docker could not contact /var/run/docker.sock` on Windows). Neither `--in-memory` dev runs nor unit mocks are substituted as PostgreSQL runtime proof.
- **Unresolved coordinator gates preserved**: PR #20 partially addressed Cloud finding (ID undisclosed by coordinator), phone-only account recovery policy, private DOB retention policy (no DOB stored), and live SMS provider selection/activation.

---

# Active execution contract — B01 PostgreSQL persistence and application services

- **Authority:** User-authorized B01 backend persistence, application-service, real PostgreSQL integration test, and local demonstration batch (2026-11-28), implementing accepted B01 rules (`AP-014` / `D-007`–`D-014` / `D-024`) and reusing accepted S1–S4 domain evaluators without changing them.
- **Baseline:** `origin/main` `86a5fa04c5158068b5ad2169072fec504879dcc9` (branch `implement/b01-persistence-service`, isolated worktree; existing `main` checkout and other worktrees preserved).
- **Assumptions and trust boundaries:**
  - `actor_id` inputs are trusted internal strings from a future approved access boundary; they do not authenticate callers or verify age/phone/identity eligibility (`D-020`–`D-023` remain unresolved).
  - Fixture plan provisioning is development/test support only, not an approved public plan-posting workflow.
  - Transport idempotency keys (`Idempotency-Key` / `idempotency_records`), HTTP routes/mappings, retention/deletion jobs, coordination/notes/messages, and placeholder `users`/`movies`/`theatres` tables are excluded.
  - Identity and catalog foreign keys are deferred until approved `D-015`/`D-020`–`D-022` schemas exist; synthetic opaque references are stored as validated non-empty text IDs (`plans.organizer_id`, `plans.movie_id`, `plans.theatre_id`, `join_requests.requester_id`).

## File manifest

### Executable paths
- `backend/migrations/0001_b01_plans_and_requests.sql` — Additive initial PostgreSQL DDL (`plans`, `join_requests`, keys, lifetime `(plan_id, requester_id)` uniqueness across all statuses, check constraints, and indexes; no derived seat-counter column or membership table, no deletion/retention triggers).
- `backend/day_backend/application/__init__.py` — Application package public exports.
- `backend/day_backend/application/models.py` — Immutable input/result DTOs, outcome/reason enums, derived plan status, and sanitized input/service types suitable for later transport mapping.
- `backend/day_backend/application/ports.py` — Framework-free unit-of-work and transaction protocols plus contention, uniqueness, persistence, and uncertain-commit error abstractions.
- `backend/day_backend/application/services.py` — `MeetupParticipationService` orchestrating pending interest creation, approve/decline decisions, withdrawal, versioned capacity resize, versioned cancellation, requester-own read, and organizer request review via accepted `day_backend.domain.*` evaluators.
- `backend/day_backend/adapters/__init__.py` — Adapters package marker.
- `backend/day_backend/adapters/postgres/__init__.py` — PostgreSQL adapter exports.
- `backend/day_backend/adapters/postgres/migrations.py` — Explicit, non-automatic transactional migration runner (`schema_migrations` bookkeeping, normalized SHA-256 checksum verification, safe repeat application, mismatch detection).
- `backend/day_backend/adapters/postgres/repository.py` — `PostgresMeetupUnitOfWork` over Psycopg-compatible connections (parameterized SQL, `READ COMMITTED`, `FOR UPDATE` plan-before-request lock order, post-lock approved count, post-lock `clock_timestamp()` UTC read, bounded `lock_timeout`/`statement_timeout`, SQLSTATE error mapping, `UNKNOWN` uncertain-commit detection, and dev/test `provision_fixture_plan`).
- `backend/tests/test_meetup_application_service.py` — Focused service, adapter-SQL-protocol, migration-runner, rollback, error-sanitization, and uncertain-commit unit tests (running in default `uv sync --locked` suite).
- `backend/integration_tests/b01/__init__.py` — B01 PostgreSQL integration test package marker.
- `backend/integration_tests/b01/test_migrations.py` — Empty DB migration, idempotent reapply, changed-migration failure, and no auto-migration on import/startup tests against PostgreSQL 17.12.
- `backend/integration_tests/b01/test_meetup_persistence.py` — Service + adapter PostgreSQL 17.12 integration tests covering all mutations (applied/rejected/unchanged), narrowly scoped reads, unauthorized/mismatched cases, lifetime duplicates across all 4 statuses, fresh-connection persistence, injected mid-write rollback, bounded contention, uncertain-commit `UNKNOWN`, and secret-free error/log verification.
- `backend/integration_tests/b01/test_meetup_concurrency.py` — Concurrent PostgreSQL 17.12 tests using explicit locks/barriers/`pg_stat_activity`: last-seat approvals, approval vs resize/cancel, withdrawal vs approval, parallel duplicate creates, and lock waiter crossing the screening cutoff.
- `backend/demo_b01.py` — Repeatable local CLI demonstration against an explicitly passed disposable PostgreSQL DSN (`--dsn` / `--env-dsn`).

### Documentation paths
- `TASK_SPEC.md` — Active contract, manifest, acceptance criteria, and execution/blocker evidence (preserving historical sections below).
- `backend/README.md` — Commands for service tests, disposable PostgreSQL B01 integration tests, and the repeatable local demo.
- `docs/data/b01-meetup-persistence.md` — Focused meetup persistence specification covering schema, invariants, lock order, migration bookkeeping, uncertain-commit handling, and deferred identity/catalog FK gates.

### Preserved boundaries
- Pure domain modules and tests (`backend/day_backend/domain/*`, `backend/tests/test_request_transitions.py`, `test_plan_cancellation.py`, `test_capacity_adjustment.py`, `test_request_creation.py`, `test_domain_composition.py`).
- HTTP wiring (`backend/day_backend/main.py`, `backend/tests/test_scaffold.py`) and frozen OpenAPI (`docs/api/openapi.yaml`, git blob SHA-256 `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`).
- Disposable harness (`backend/integration_tests/conftest.py`, `test_postgres.py`), foundation tests (`backend/foundation_tests/*`), `backend/pyproject.toml`, `backend/uv.lock`, `android/**`, `.github/**`, and B02/B03 policy status.

## Acceptance criteria and verification status
- **Tests-first RED (observed):**
  - `uv run --locked python -m pytest -W error tests/test_meetup_application_service.py`: exited `2`, `0 collected / 1 error` (`ModuleNotFoundError: No module named 'day_backend.adapters'`, `0.45s`).
  - `uv run --locked --group postgres python -m pytest -W error integration_tests/b01`: exited `2`, `0 collected / 3 errors` (`ModuleNotFoundError: No module named 'day_backend.adapters'`, `0.58s`).
- **Implementer-executed checks (Windows x64 host, `uv 0.13.9`, `CPython 3.12.16`):**
  - `uv lock --check`: **passed** (exit `0`).
  - `uv sync --locked`: **passed** (exit `0`).
  - `uv run --locked python -m pytest -W error tests/test_meetup_application_service.py`: **7 passed in 0.34s** (exit `0`).
  - `uv run --locked python -m pytest -W error`: **589 passed in 3.86s** (exit `0`; includes all 582 existing domain/composition/scaffold tests + 7 new application/adapter/migration tests).
  - `uv sync --locked --group postgres --group quality`: **passed** (exit `0`, installed `psycopg==3.3.9`, `psycopg-binary==3.3.9`, `pyyaml==6.0.3`, `tzdata==2026.6`).
  - `uv run --locked --group quality python -m pytest -W error foundation_tests/test_boundaries.py`: **4 passed in 0.10s** (exit `0`). Note: `foundation_tests/test_contract.py::test_frozen_contract_bytes_and_structure` checks raw working-tree bytes on Windows CRLF checkout (`86b6a642...`), while `git cat-file blob HEAD:docs/api/openapi.yaml` SHA-256 is **`f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`** (preserved unchanged).
  - `uv run --locked --group postgres python -m py_compile demo_b01.py` and `demo_b01.py --help`: **passed** (exit `0`).
  - `uv run --locked --group postgres python -m pytest --collect-only -q integration_tests`: **16 tests collected in 0.14s** (5 existing + 11 new B01 tests).
- **PR #20 correction batch (`PR20-R1`–`PR20-R4` on `706a7450ebc372079cda3a19c7713d941dd52722`):**
  - `PR20-R1`: `_map_db_exception` in [repository.py](backend/day_backend/adapters/postgres/repository.py) now treats `COMMIT` failures as `CommitUncertainError` (`UNKNOWN`/`COMMIT_UNCERTAIN`) only when `sqlstate` is absent or connection-class (`08xxx`); deterministic server SQLSTATE rejections during `COMMIT` (e.g. deferred `40001`/`23505`) fall through to confirmed-rollback outcomes. Added unit + deferred-trigger PostgreSQL regression tests with fresh committed-state verification.
  - `PR20-R2`: [test_migrations.py](backend/integration_tests/b01/test_migrations.py) now provisions and drops a unique isolated empty database (`day_mig_<hex>`) inside the disposable `conftest.py` PostgreSQL 17.12 server for each migration test rather than sharing `day_test`.
  - `PR20-R3`: [test_meetup_concurrency.py](backend/integration_tests/b01/test_meetup_concurrency.py) now asserts exact mutually exclusive serial outcome branches across last-seat approvals, approval vs shrink, approval vs cancel, withdrawal vs approval, and parallel duplicate creates, plus fresh-connection verification of plan rows, occupancy, versions, request rows, and lifecycle timestamps.
  - `PR20-R4`: `test_lock_waiter_crossing_screening_cutoff_fails_closed` uses a `2.5s` lead window (`lock_timeout_ms=10000`) and asserts `clock_timestamp() < starts_at` after `pg_stat_activity` proves the contender is blocked on `FOR UPDATE`, ensuring pre-cutoff blocking before releasing at cutoff.
- **Note on earlier Codex Cloud independent run (`706a745`):** Codex Cloud ran the full Linux Docker PostgreSQL 17.12 integration suite (`14 passed, 2 failed` under `PR20-R2`), 3 repeated concurrency sessions (`4 passed` each), `demo_b01.py`, and full foundation suite (`17 passed`) on `706a745`. Post-fix live PostgreSQL 17.12 checks on this Windows host remain **Blocked** due to missing Linux Docker `/var/run/docker.sock` and await Codex Cloud re-verification on the revised head.

---

# Active execution contract — VME B01-S2 pilot

Authority: AP-018, user VME adoption/pilot instruction. S2 implementation authorized; S3/S4 explicitly excluded. PR #9 already merged at 4d8e843 after prior exact-head/base/clean verification; current readback matches reviewed head 3369d05fa708df390c4cebe8ca5ff120e288294c and base b296199. Do not merge it again. PR #10 is now merged documentation, a separate batch proposal, not authority for S3/S4.

Scope: implement only backend/day_backend/domain/plan_cancellation.py and backend/tests/test_plan_cancellation.py, following docs/development/tasks/b01-plan-cancellation-proposal.md exactly, including internal version/precedence/retry choices now authorized by this pilot. Frozen snapshots/outcomes, organizer -> stale -> closure, UTC supplied clock, no mutation; applied cancellation True/+1 version, rejected None/0. Test S1 composition without changing S1. Trusted inputs do not establish database concurrency/atomicity or authentication.

Ownership: Manager /root owns AGENTS.md, TASK_SPEC.md and checkpoint governance only. Single Backend writer /root/b01_backend owns both new executable paths in isolated /workspace/day-vme-writer, branch worker/vme-s2; may commit those paths only. Independent /root/vme_verify is read-only High domain/architecture/code/evidence reviewer in separate detached worktree. Fresh focused inputs: this contract, reviewed S2 proposal, accepted B01 rules and S1 module/tests only as needed. No other agents needed. Actual inherited runtime models undisclosed.

Success: write failing acceptance tests first, record real red result, implement and loop until targeted and full default backend pytest pass with -W error, approved uv0.13.9/Python3.12.16. Run uv lock --check, uv sync --locked; targeted tests/test_plan_cancellation.py and full backend suite; repeat affected checks after corrections/integration. Verify exact two executable additions, frozen OpenAPI SHA256 f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b and unchanged S1/wiring/dependencies/workflows/database/Android. No persistence/endpoints/auth/UI/migrations/dependencies. Independent review of actual integrated diff and evidence required; correct findings autonomously within scope.

Recovery: baseline 4d8e8439e1842669b88e4344f500a002d8874ea8. Pilot implemented; writer explicitly handed ownership to Manager; independent review completed without actionable findings. Manager integrates scoped commit, updates this recovery state/checkpoint records once, publishes one reviewed PR with separate workflow and pilot commits, stops for human acceptance before merge. No routine repeated worker documents. Escalate unresolved requirements, sensitive decisions, scope expansion or unresolvable blockers only.

Measurement start: 2026-11-25 13:56:55 UTC (tool clock). Count documentation paths, approval interactions, agent dispatches, elapsed time, executable diff, test results/findings; tokens only if exposed. Compare S1 only where recorded; no inferred savings.

## Checkpoint evidence and efficiency

Writer commit 54d6b38 integrated as 9750ec8; ownership returned, clean writer worktree. Tests-first RED: targeted pytest exited2 on missing cancellation module, 0 collected/1 error, 0.12s before source existed. First implementation passed; no source corrective iterations. Initial root uv command lacked pyproject; corrected backend cwd with no file impact. Approved lock/sync passed. Manager after integration: targeted103 passed (0.14s), full232 passed (0.73s), warnings errors. Writer full232 passed (1.00s). Whitespace/checksum/executable allowlist passed; S1/HTTP/dependencies/workflows/database/Android unchanged. Independent /root/vme_verify completed code/test/architecture review at9750ec8 without actionable findings, independently passed lock/sync, targeted103(.14s)/full232(1.15s), -Werror; no corrections needed. User subsequently authorized conflict resolution and merge under AP-019 on 2026-11-26.

| Observable metric, delivery scope | VME S2 pilot | S1 implementation delivery |
| --- | --- | --- |
| Documentation paths changed | 6 (AGENTS, TASK_SPEC, phase, register, approval log, backlog) | 7, measured a8d256c..5807f30 |
| Human implementation approval messages | 1; no additional approval requested during work | 1; later acceptance/merge excluded from both |
| Agent task dispatches | 2: one writer follow-up, one fresh reviewer spawn; Manager excluded | 4 initial implementation/review roles; follow-ups not exhaustively counted |
| Executable diff | 2 new files, +312/-0 lines (85 module,227 tests) | 2 new files, +369/-0 lines (139 module,230 tests) |
| Targeted/full default backend tests | 103/232 passed | 119/129 passed, independently repeated |
| Review findings | 0 actionable | 1 low governance formatting issue corrected/verified |
| Duration | Tool clock start13:56:55 UTC; integration checkpoint14:00:17 UTC =3m22s, not total delivery duration; PR publication14:01:36 UTC =4m41s from start | Comparable clock-bounded total unavailable |
| Tokens/cost | Not exposed | Not exposed |

Counts differ in task complexity and test parametrization; no causal speed, token or cost saving claim. Source counts from actual Git diffs, S1 evidence consulted only for this comparison. No runtime/DB concurrency claims. Final recovery state and independent review follow at acceptance handoff; only human acceptance/merge remains intended blocker, S3/S4 excluded.

Final recovery: workflow commit a37b9bd, pilot commit9750ec8, checkpoint records committed separately. Writer and reviewer worktrees preserved; no overlapping ownership. [PR #11](https://github.com/adityacheruku/DAY/pull/11) merge authorized by the user under AP-019; main documentation conflicts resolved without executable changes. S3/S4 untouched.

## AP-019 merge recovery

User requested PR #11 conflict resolution and merge on 2026-11-26. Main advanced to c72e5e7 through documentation PR #10. Resolved five Markdown conflicts preserving main milestone/contracts/AP-017/D-041/D-042 plus VME/AP-018 (decision renumbered D-043 to avoid collision) and S2. No executable bytes changed from reviewed 7d4a487. Post-resolution targeted103/full232 passed with -W error (0.16s/0.82s). Independent review confirmed unchanged executable bytes and preservation of main records; low finding VME-M1 (separated decision table row) corrected. Verify final remote main after authorized merge. No S3/S4 work authorized.

## B01-S3 capacity adjustment — authorized scope and evidence

Authority: User authorized B01-S3 capacity adjustment only on 2026-11-26 from baseline `c7b5111be43d3abdd73ead9b8062b071f5445255`, following the reviewed S3 contract in `docs/development/milestones/b01-domain-core.md`.

Scope: Implement only `backend/day_backend/domain/capacity_adjustment.py` and `backend/tests/test_capacity_adjustment.py` on isolated branch `implement/b01-s3`. Precedence: validate -> organizer -> version -> closure -> occupancy floor -> same-value check. S4, persistence, endpoints, authentication, UI, migrations, dependencies, S1/S2 changes, hosted CI, merge, and deployment remain excluded.

Verification evidence (isolated `uv 0.13.9` and `CPython 3.12.16` in `backend/`):
- Tests-first RED: `uv run --locked python -m pytest -W error tests/test_capacity_adjustment.py` exited `2` (`0 collected / 1 error`, `ModuleNotFoundError: No module named 'day_backend.domain.capacity_adjustment'`, `0.22s`).
- Locked dependency checks: `uv lock --check` exited `0`; `uv sync --locked` exited `0`.
- S3 tests: `uv run --locked python -m pytest -W error tests/test_capacity_adjustment.py` exited `0` (`201 passed in 0.23s`).
- S1/S2 regression: `uv run --locked python -m pytest -W error tests/test_request_transitions.py tests/test_plan_cancellation.py` exited `0` (`222 passed in 0.32s`).
- Full backend suite: `uv run --locked python -m pytest -W error` exited `0` (`433 passed in 1.72s`).
- Frozen OpenAPI git blob SHA-256 verified unchanged: `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`.
- Independent review: Pending Codex independent inspection and testing of the submitted PR head; implementation tests do not constitute independent review.

## B01-S4 and I1 pure-domain batch — authorized scope and evidence

Authority: User authorized the remaining B01 pure-domain batch (S4 request creation/lifetime lookup evaluation and I1 domain composition tests) on 2026-11-26 from baseline `bd9b12fabcf66d74e0a217ec5a74b7d60744238b`, following the reviewed contracts in `docs/development/milestones/b01-domain-core.md`.

Scope and ownership:
- Antigravity implements the complete approved batch in isolated worktree/branch `implement/b01-s4-i1`:
  - `backend/day_backend/domain/request_creation.py` (S4)
  - `backend/tests/test_request_creation.py` (S4)
  - `backend/tests/test_domain_composition.py` (I1)
- S1/S2/S3 modules and tests remain unchanged. Persistence, database changes, endpoints, authentication, UI, dependencies, hosted CI activation, spending, merge, and deployment remain excluded.
- Lifetime uniqueness is evaluated against supplied trusted history only; pure sequential tests do not establish durable or concurrent uniqueness.

Verification evidence (isolated `uv 0.13.9` and `CPython 3.12.16` in `backend/`):
- S4 tests-first RED: `uv run --locked python -m pytest -W error tests/test_request_creation.py` exited `2` (`0 collected / 1 error`, `ModuleNotFoundError: No module named 'day_backend.domain.request_creation'`, `0.26s`).
- Locked dependency checks: `uv lock --check` exited `0`; `uv sync --locked` exited `0`.
- S4 tests: `uv run --locked python -m pytest -W error tests/test_request_creation.py` exited `0` (`144 passed in 0.18s`).
- I1 composition tests: `uv run --locked python -m pytest -W error tests/test_domain_composition.py` exited `0` (`5 passed in 0.20s`).
- Full backend suite: `uv run --locked python -m pytest -W error` exited `0` (`582 passed in 1.82s`).
- Frozen OpenAPI git blob SHA-256 verified unchanged: `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`.

Recovery state: Batch implemented, verified, committed in reviewable S4/I1/governance commits, and submitted as one unmerged PR for Codex Cloud independent inspection and testing before human acceptance.

## B01-S4/I1 accepted checkpoint (carried from `08a756100fca97fe5ac38ee0404460b3c04cdd0b`)

- Separate checkpoint branch `checkpoint/b01-s4-i1-accepted` (`08a756100fca97fe5ac38ee0404460b3c04cdd0b`, untouched/unmerged) records human acceptance and merge of PR #13 (`09564f2be7309f464ee74d047137f9408b316847`) onto `main` at `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2` on 2026-11-26.
- Independent verification on the accepted head passed `uv 0.13.9`/`Python 3.12.16` lock check/sync, S4 144, composition 5, full default backend 582 (`-W error`), and a supplementary 7,800-case creation/coherence/precedence/purity matrix, with only the 4 allowed paths changed, S1/S2/S3 byte-identical, and frozen OpenAPI SHA-256 `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`. Pure sequential tests do not establish durable uniqueness, database concurrency, or atomicity.

## B02 eligibility (18+) and public-age design proposal — active contract (`AP-020`)

Authority: User authorized full B02 research and design-proposal completion on 2026-11-26 (`AP-020`) from verified `main` baseline `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2` (private repo `adityacheruku/DAY`). On 2026-11-26, the human explicitly confirmed **India** as the initial MVP launch region (`AP-021`, `D-015` region scope only; catalog source/licensing/operations remain Deferred; grants no method, collection, restriction, spending, or implementation approval).

Scope and ownership:
- Antigravity authors the decision packet and checkpoint records on isolated branch `proposal/b02-eligibility-public-age`:
  - `docs/product/decisions/b02-eligibility-public-age-proposal.md`
  - `TASK_SPEC.md`
  - `docs/development/task-backlog.md`
  - `docs/governance/phase-status.md`
  - `docs/governance/decision-register.md`
  - `docs/governance/approval-gates.md`
- Excluded: product implementation, provider activation/signup/live testing, personal-data collection, `docs/api/openapi.yaml` edits, database migrations, Android screens, dependency/lockfile edits, B03 implementation, hosted CI activation, spending, merge, and deployment.
- `D-020` and `D-021` remain **Blocked** until human decisions resolve assurance method/standard (`D-020` / `G-04` / `G-07`, and `G-02` if applicable) and public-age provenance/missed-confirmation policy (`D-021` / `G-05` / `G-06`). Initial launch region (`D-015` India) is already confirmed under `AP-021`; catalog operations remain Deferred.

Verification and recovery state:
- Revised proposal addresses Codex Cloud findings `B02-R1`–`B02-R8` and `B02-N1`–`B02-N6`, records `AP-021` (India initial MVP launch region), withdraws `C2` as default recommendation, recommends deferring `D-020` method selection/activation pending bounded India research and `G-04` standard approval, and keeps `D-020`/`D-021` Blocked.
- Static verification: relative Markdown links, formatting/trailing whitespace, scope allowlist (6 documentation paths only), absence of abbreviated `.../` URLs or personal data/secrets, preserved B01 checkpoint facts (`08a756100fca97fe5ac38ee0404460b3c04cdd0b`), unchanged executable/workflow/Android/database/dependency files, and frozen OpenAPI git blob SHA-256 (`f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`).
- Independent review: Pending Codex Cloud independent re-verification of the revised PR #14 head before human decisions and merge; Antigravity checks are preparation verification, not independent review.

## B03 authentication, phone-verification, linking, and recovery proposal (`AP-022`)

Authority: User directed proceeding to a bounded B03 authentication-design proposal on 2026-11-26 (`AP-022`), followed by Codex Cloud correction batches (`B03-R1`–`B03-R8` at `3fa3b76`, then `B03-C1`–`B03-C5`) on PR #15.

Process & baseline record (process correction):
- Requested `main` baseline: `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`
- Actual stacked PR base: `45e65ed034870411047e123ef1a9cddc8db894ae` (branch `proposal/b02-eligibility-public-age`, unmerged PR #14)
- Reviewed PR #15 heads prior to this correction batch: `1990dc48841a058836192bf9a1d9ca0db23b4898`, then `3fa3b767b786b922862d0222508b901821144d69`
- Stacking disclosure: Branching `proposal/b03-auth-phone-linking` from unmerged PR #14 head `45e65ed034870411047e123ef1a9cddc8db894ae` instead of `main` (`91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`) was an authoring choice—not prior authorization to stack branches—and creates a merge-order dependency on unmerged PR #14 (`B02`). Reviewed commit history and stack base are preserved without force-pushing, merging, or retargeting.

Scope and ownership:
- Antigravity owns the documentation-only B03 correction batch on `proposal/b03-auth-phone-linking`:
  - `docs/product/decisions/b03-auth-phone-linking-proposal.md`
  - `TASK_SPEC.md`
  - `docs/development/task-backlog.md`
  - `docs/governance/phase-status.md`
  - `docs/governance/decision-register.md`
  - `docs/governance/approval-gates.md` (already recorded `AP-022` in earlier commit; unchanged in B02 base files)
- Models B02 eligibility strictly as an unresolved external dependency (`D-020`/`D-021` remain Blocked; B02 proposal bytes remain identical to `45e65ed034870411047e123ef1a9cddc8db894ae`); keeps `D-022` Blocked and `D-023` Deferred; keeps automated heuristic recycled-number reassignment unresolved; treats Google Play Integrity API as an evaluated optional pre-gate; makes no API/schema/Android/backend/frontend edits; authorizes no spending, DLT registration, or implementation.

Verification and recovery state:
- Revised proposal and governance updates address Codex Cloud findings `B03-R1`–`B03-R8` and `B03-C1`–`B03-C5`, plus the PR #15 stacking baseline process correction.
- Static verification: relative Markdown links, formatting/trailing whitespace, scope allowlist (6 B03 paths only from `45e65ed034870411047e123ef1a9cddc8db894ae`), unmodified B02 proposal bytes, no abbreviated `.../` URLs, preserved B01 checkpoint facts (`08a756100fca97fe5ac38ee0404460b3c04cdd0b`), unchanged executable/workflow/Android/database/dependency files, and frozen OpenAPI git blob SHA-256 (`f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`).
- Independent review: Pending Codex Cloud independent re-review of the revised PR #15 head before human decisions (`D-022`/`D-023`) and merge.

## Debug-only D02 withdrawal journey & PR #16 corrections (`PR16-R1`–`PR16-R5`, `PR16-C1`–`PR16-C4`)

Authority & refs:
- User authorized continuing the debug-only D02 withdrawal journey from accepted `D02-pending` master `aac6b9cba35f69b6b1d65df8a8856e9e11066538` and addressing Codex Cloud findings `PR16-R1`–`PR16-R5` and `PR16-C1`–`PR16-C4` on draft [PR #16](https://github.com/adityacheruku/DAY/pull/16).
- Base (`main`): `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`; prior reviewed heads: `c512c221271e9dfe189a63c6d5bd49618d77c311`, `1522f3f4383a9c83262db1f6f2e9592e85a3e391` (`R1`–`R5` code/harness), `510596eb68297e75d0580bd84d13e1d5865c9b9f` (prior evidence head); `C1`–`C4` source/harness commit: `10e5abf61a908a067fe7957100e3c995b9b41b7d` (followed by separate evidence/closure commit).

Allowed correction scope:
- Debug Android source set only (`android/app/src/debug/**`), `android/tests/run_d02_journey.py`, `android/README.md`, `android/review-evidence/d02-journey/**`, and `TASK_SPEC.md`.
- Release Android sources (`android/app/src/main/**`), dependencies/Gradle pins, backend, real auth/persistence/networking, and frozen `docs/api/openapi.yaml` (`f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`) remain unchanged.

| Finding | Correction & Evidence | Remaining Limitation / Unresolved Choice |
| --- | --- | --- |
| `PR16-R1` | Added per-meetup `hasUnresolvedWithdrawal` guard and idempotent `confirmWithdrawal` / `resolveCheckAsStillPending` reducers in `D02JourneyModels.kt`; `Confirm -> Unknown -> Check -> Still pending` keeps guard active and exposes only `"Check latest status"`. Verified repeated checks and Back navigation keep `sentWithdrawalCount == 1`. | Conclusive pre-withdrawal rejection is not modelled automatically without a real backend transport contract. |
| `PR16-R2` | Removed claims of durable background processing/server dispatch; moved simulation/policy disclosures into `ReviewerPanelDialog`, `android/README.md`, and `android/review-evidence/d02-journey/README.md`; verified process recreation resets in-memory fixtures. | Terminality and sent-operation continuity exist only within the retained in-memory fixture session. |
| `PR16-R3` | Restored approved copy (`"Express interest"`, `"Awaiting organizer approval. No place is reserved."`, `"Withdraw your request?"`, `"You cannot submit another request for this meetup, even if places become available."`, `"Keep request"`, `"Withdraw request"`, `"We could not confirm the result. Check the latest status."`). | Final production product copy remains governed by `B01`/`B04` review. |
| `PR16-R4` / `PR16-C4` | Separated `clean_preview` mode from `ReviewerPanelDialog`; kept `Profile` limited to `"Aarav Mehta, 28"`; preserved master colors unchanged; corrected all disclosures to contrast accepted-master colors (`#FFFFFF`, `#13171C`, `#49454F`, `#B3261E`, `#1B4EB4`, `#E6E6E6`) against earlier approved tokens (`primary #1F4E79`, `background #F6F7F9`, `text #1B1F23`, `outline #6B7280`), removing irrelevant Material default references. | Reconciling accepted-master colors vs earlier approved tokens remains an unresolved visual specification choice. |
| `PR16-R5` / `PR16-C1`–`C3` | Updated `run_d02_journey.py` (`10e5abf`, SHA-256 `e0dacac2f7b834aa31c5c4fb841c0b26d10b7dbcfb50b28fdcf5ec920be905ce`): bound `assert_selected_tab` + negative `--self-test-only` regression, full `Confirm -> Unknown -> Check -> Still pending -> Check -> Still unknown -> Check -> Still pending -> Check -> Confirmed withdrawn` sequence (`sent=1`), navigate-away/back terminality check, fresh APK install provenance (`verified_fresh_install_of_recorded_apk`; `--skip-install` marked `unverified`), honest TalkBack/accessibility split, and repaired exact commit provenance (`1522f3f4383a9c83262db1f6f2e9592e85a3e391` & `10e5abf61a908a067fe7957100e3c995b9b41b7d`). | TalkBack swipe reading order, modal swipe traversal containment, focus return to initiating `"Withdraw request"`, and speech/earcons/live announcements remain **unverified** (only `TalkBackService` binding, geometry/labels, modal hierarchy exclusion, and keyboard TAB/Back focus were verified; `LiveRegionMode.Polite` declared in source). |

Verification & recovery state:
- Source/harness commit `10e5abf61a908a067fe7957100e3c995b9b41b7d` built `app-debug.apk` SHA-256 `f44926b10bfb15bf914e490dda7e980d425a85b8a69e388b33db7fc089968c53` (`11,608,970` bytes); `:app:assembleDebug :app:lintDebug :app:testDebugUnitTest` passed (`0` lint errors, `4` warnings: `GradleDependency`, `ModifierParameter`, `DataExtractionRules`, `MissingApplicationIcon`; `NO-SOURCE` unit tests); `python tests/run_d02_journey.py` freshly installed and passed on `emulator-5554` (`Pixel_6a`, Android 13 / API 33, `420 dpi`, `1080x2400`) with font/accessibility settings restored cleanly.
- Pending Codex Cloud bounded closure verification of revised draft PR #16 head; PR remains draft/unmerged.


## Final bounded integration checkpoint — 27 November 2026 (AP-023)

This checkpoint supersedes earlier pending-review/merge recovery statements for this integration batch; earlier evidence and dated snapshots remain historical. Human authorization covers recovery of the already-reviewed B03 proposal, surgical reconciliation and acceptance of the debug-only PR #16 prototype, and review/merge of the PR #17 learning standard. No further implementation is authorized.

| Order | Integrated work | Remote merge SHA |
| --- | --- | --- |
| 1 | B03 recovery PR #18, preserving PR #15 merge/history; decision-table wording aligned with Section 6.2 without selecting thresholds/retention | `5d0185d0af9ba333cb8c5fa0381ee666f355c2bc` |
| 2 | PR #16; reviewed prototype `2124dae0e810b46f96088fe882532b0ae23bbd95`, reconciled head `b37a295446ba017ab41a2c51fd40b60910df2103` | `43eb02fe4d798f58d62442412d6c452b862c2028` |
| 3 | PR #17; two authored files unchanged from `f37d3c1d73cde48cc9b1c49cbaba6abdf3dafe49`, reconciled head `1028123a685b2ee512978d82b0da341be2f6f32a` | `e9552e616d31632ad1f4f39dbfc01461f3f95f43` |

Execution and verification: one writer in isolated worktrees; distinct read-only reviewer found no actionable findings in the actual integration diffs. B03 recovery preserves `d59228e42f3de4336246fdcd2b1ddb505dbbdb06` and reviewed `b4086f86fe5743fb02ede21dbd665aee36ba439e` ancestry. PR #16's only conflict was TASK_SPEC: retained the current B01/B02/B03 records and appended its exact reviewed debug-prototype section. No executable, harness, evidence, dependency or build-configuration bytes changed from reviewed `2124dae...`; its harness `--self-test-only` passed again. PR #17 integrated cleanly; its PR #16 snapshot remains a dated historical record, not present merge status. Original checkpoint checkout/branch remains clean at `08a756100fca97fe5ac38ee0404460b3c04cdd0b`.

Checks: exact head/base/main, clean mergeability and absence of blocking checks/findings rechecked before each merge; whitespace, scoped paths, relative links, source equality and frozen OpenAPI SHA-256 `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b` verified. Earlier pinned-toolchain builds are historical evidence, not newly executed integration builds. Documentation-only reconciliation did not require new application builds/tests. Hosted workflows remain manual and gated; none dispatched and no CI settings changed. Remote CI-variable inspection was inaccessible (HTTP 403), so its value is not independently claimed.

Remaining limits: in-memory prototype resets on recreation/process loss; no durable/server guarantees. TalkBack accessibility-focus traversal, focus return, speech/earcons and announcements remain unverified; accepted-master versus earlier approved-token palette remains unresolved. Prototype acceptance is not release readiness. B02/B03 integration approves no method, provider, collection, restriction, retention, spending or implementation: D-020/D-021/D-022 remain Blocked and D-023 Deferred. Preserve all branches/history; no force-push, deployment or production action. Recovery baseline before this documentation checkpoint is remote main `e9552e616d31632ad1f4f39dbfc01461f3f95f43`; final checkpoint merge and remote-main SHA are reported in the completion handoff.

## Issue #25 — recovery nonce limits and cleanup

- **Cause:** unauthenticated `recovery_start` nonces had no budget and nothing ever deleted `auth_nonces`.
- **Change:** per-IP (`recovery_start`, shared `unknown` bucket when no IP) and per-account budgets via `otp_abuse_limits` scope kinds `nonce_ip` / `nonce_acct` (migration `0005`); 429 `rate_limited` counts persist; bounded purge (batch 200, grace 1h) of expired nonces and counters older than the previous window, run on each successful issue. No global cap (a full cap would block recovery for everyone). Limits are configurable via `DAY_NONCE_*` env vars; see `backend/README.md`.
- **Pilot defaults (approved by owner 2026-12-11):** 10 nonces per IP per hour (approved first); 20 per account per hour (proposed by Claude, approved by owner afterwards the same day); TTL unchanged (300s).
- **Evidence:** `backend/tests/test_auth_nonce_limits.py`; Postgres concurrency test in `backend/integration_tests/b01/test_auth_postgres.py`.
- **Limits:** no scheduler, so cleanup depends on traffic; shared mobile IPs share one budget; production startup wiring of the env loader does not exist yet; per-IP limits do not bound total table size against many IPs or a large IPv6 range, and the owner declined a global cap.

---

# Active execution contract — issue #27 create meetup, PR 1 of 3 (2026-12-12)

- **Authority:** the user approved the #27 contract draft (`docs/api/issue-27-create-meetup-contract-proposal.md`) and said to start. No route, adapter, migration, merge or deployment in this PR.
- **Scope:** `backend/day_backend/domain/plan_creation.py`, `backend/day_backend/application/creation.py`, `backend/tests/test_meetup_creation_service.py`.
- **Acceptance:** the PR 1 test list in the contract passes under `-W error`; existing backend tests stay green.
- **Evidence:** RED (module missing), then review-finding RED (7 failed), then GREEN: 53 new tests, 809 full backend, warnings as errors. Foundation: 20 passed, 1 known Windows line-ending failure.
- **Review:** independent read-only review found two raising inputs (extreme years, broken catalog timezone) and a weak test double; all three fixed. The fixes were not re-reviewed.
- **For PR 2:** `lock_organizer` takes `FOR UPDATE` and excludes age-restricted accounts; `insert_plan` marks the transaction as written; migration 0008; concurrency tests for the limit of 5 and the similar-meetup warning.
- **For PR 3:** pass `require_active_account=actor.account_backed`; reject over-long, untrimmed or NUL identifiers in the request schema.

---

# Active execution contract — issue #27 create meetup, PR 2 of 3 (2026-12-12)

- **Authority:** the user asked to start PR 2. Stacked on PR #72. No HTTP route, merge or deployment.
- **Scope:** create-meetup methods in `adapters/postgres/repository.py`, migration `0008_catalog_theatre_timezone.sql`, `integration_tests/b01/test_issue27_creation.py`, the migration lists in `test_migrations.py`.
- **Acceptance:** the PR 2 test list in the contract passes on real PostgreSQL, including concurrent limit and similar-meetup tests.
- **Evidence:** RED (9 of 10 failed; the tenth passed for the wrong reason and was tightened), then GREEN. PostgreSQL 17.12 (tag image, Windows Docker harness copy): 52 passed, 1 known Windows-only failure (`test_unavailable_postgres_fails_with_connection_refused`). Backend 809 passed; foundation 20 passed, 1 known CRLF failure.
- **Review:** independent read-only review found no production bug and two test gaps (cancelled/past plans not covered; deletion race accepted either result). Both closed; removing either the status or the start-time filter now fails the new test.
- **Before the PR 3 route is used:** migration 0008 must be applied. There is no production migration runner; `apply_migrations` is run by the operator.

**Change before merge (user decision, 12 Dec 2026):** the movie and theatre catalog is two lists, not pairs. Migration `0008_catalog_theatres_movies.sql` replaces the earlier 0008, `DbCatalog` and the create lookup read the new tables, and `catalog_meetups` is left unused. The PR 3 route gains `GET /slice/v1/catalog`. Catalog owner not yet named.

---

# Active execution contract — issue #27 create meetup, PR 3 of 3 (2026-12-12)

- **Authority:** the user asked for PR 3, tests first. Stacked on PR #73, which was not merged. No merge or deployment.
- **Scope:** `POST /slice/v1/organizer/meetups` and `GET /slice/v1/catalog`, catalog read, production wiring, slice OpenAPI. `docs/api/openapi.yaml` untouched.
- **Addition to the contract's error shape:** `similar_meetup_exists` returns `ErrorEnvelope` plus `plan_id`; no other error changes.
- **Evidence:** RED (56 route tests failed before the routes existed), then GREEN: backend 867 passed; foundation 21 passed, 1 known CRLF failure; PostgreSQL 17.12 (tag image, Windows Docker harness copy) 66 passed, 1 known Windows-only failure.
- **Review:** independent read-only review found no blocking bug. Its untested-production-wiring finding is closed (test fails without the wiring); that test was not re-reviewed.
- **Known limits:** very deeply nested or non-UTF-8 bodies get FastAPI's 400 rather than `ErrorEnvelope` (unchanged behaviour); a catalog row added under 30s ago can show as "Unavailable" in meetup names; `dev_slice_server.py` does not serve the two new routes.
- **External review (12 Dec):** fixed `+04:90` offsets being accepted (test failed first), the client retry rule (keep the saved request on 401/403), the status list and the rollout order. Not changed: the warning stays client-side; the 201 body stays a fresh read.

---

# Active execution contract — issue #30 catalog CSV import (2026-12-12)

- **Authority:** the user asked for the import script after #27 PR 3. Stacked on PR #73. No database was changed.
- **Scope:** `backend/import_catalog.py` (CSV to one SQL transaction) and its tests.
- **Choice made by Claude:** for an existing id only `active` changes unless `--allow-changes` is given (tightened after external review); rows absent from the CSV are left alone.
- **Evidence:** RED (module missing; then 3 failures for review findings), GREEN: backend 837 passed; foundation 20 passed, 1 known CRLF failure; PostgreSQL 17.12 (tag image, Windows Docker harness copy) 66 passed, 1 known Windows-only failure.
- **Review:** independent read-only review found no blocking bug. Fixed: Excel `TRUE`/`FALSE`, the missing stop-on-error `psql` command, the stale-output warning; the fixes were not re-reviewed. The rollback integration test runs the script as one query, so it does not itself prove `BEGIN`/`COMMIT`; the reviewer checked that with `psql`.
- **External review (12 Dec):** `--out` must be `.sql` (it could overwrite an input CSV); silent renames now need `--allow-changes`. Tests failed first.

---

# Active execution contract — issue #69 Android Google-first sign-in (2026-12-12)

- **Authority:** issue #69, following #61 (D-046).
- **Scope:** `android/` only. No backend, contract or `docs/api/openapi.yaml` change.
- **Success checks:** sign-in stores a session; a `profile_incomplete` user browses and Join opens the profile screen; Join works after saving; each rejection message shows; `phone_unverified` shows the banner and no phone screen; existing Android tests pass.
- **Choice made by Claude:** name and `verification_state` are read from `/auth/v1/account/status` (same values as `/slice/v1/me/access`, one call fewer). The app shows the phone-first start only when the server answers `google_signin_disabled`.
- **Evidence:** RED (new tests did not compile: the features were missing), then GREEN: `assembleDebug`, `lintDebug` (warnings only), `testDebugUnitTest` 31 passed.
- **Review:** independent read-only review found no serious or privacy bug. Fixed with tests first: late Join refusal overriding another screen, failed status read after saving, name over 100 characters, untested profile request body. Fixed without a test: Retry also rereads the status after a phone block. The fixes were not re-reviewed.
- **Not tried:** real Google sign-in (#34), Compose screens on a device.
- **Open for #66:** the server also refuses browsing for `phone_unverified`, so the banner shows over an empty list.
