# India pilot readiness

Baseline `c3327dc` includes B01 persistence, the connected meetup slice and merged authentication PR #22. The user requested implementation of the rollout plan on 2026-12-11, with an invited India pilot and no paid services. Deployment, provider activation and spending remain separate approval gates.

## Verified 2026-12-11

- Repository cloned from GitHub; clean baseline. GitHub repository metadata reported public visibility. Confirm visibility is intended and review history for exposed secrets without printing them.
- Pinned CPython 3.12.16 and uv 0.13.9: locked default backend suite passed 611 tests; the quality group foundation suite passed 20. Frozen OpenAPI SHA-256 remains `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`.
- Default backend `day_backend.main:app` only serves health. The connected dev server uses development authentication and providers. Production composition and credentials have not been verified.
- Android production application ID and signing are unresolved. The release launcher has no configured backend URL or Google client ID. Android organizer creation and approval/decline screens were not found in source review. The backend lacks a normal meetup-creation endpoint. The connected slice defaults to a synthetic catalog with fabricated fallback values, which must not serve production.
- Android Gradle 8.13 with Temurin 17.0.21.1+2 assembled the debug APK. Debug lint passed and debug unit-test XML reports 20 tests and zero failures. Three debug APK metadata tests passed. The build warned that one native graphics library could not be stripped and that Android analytics settings could not be written to the read-only home directory. No device or Compose guard runtime test ran.
- Docker access was denied. Device, TalkBack and final release tests require their respective environments. Earlier 17.4 and pre-final emulator reports are historical evidence, not pinned 17.12 or final-build device proof.

## Remaining gates

1. Independently review and test merged auth/recovery and meetup integration, including the pinned PostgreSQL 17.12 concurrency fixture and current Android build.
2. Resolve the independent security findings before public exposure: unknown Google JWT key IDs trigger serialized outbound JWKS refreshes and the response has no size bound; unauthenticated recovery nonce issuance has no visible per-client budget or demonstrated cleanup in the reviewed path. Review controls and test concurrency, rotation, limits and cleanup.
3. Design and implement production composition with explicit configuration, secrets, lifecycle, real provider adapters, and fail-closed startup. Confirm no fixture or debug routes reach the release.
4. Implement host-facing meetup creation and decisions, integrate them with the approved API, and verify the full participant/organizer journey.
5. Select and verify no-cost WhatsApp-first delivery, hosting and PostgreSQL capacity, Google client configuration, approved signing/application ID, backup and restore. If no suitable free service exists, stop the dependent rollout and request a specific spending decision.
6. Resolve catalog sourcing, moderation, privacy/terms, retention, support and manual DOB review operations. Obtain applicable legal and product decisions before collecting pilot data.
7. Review release configuration, logging, secret handling and access controls independently. Test physical-device accessibility, 200% scaling and real-provider delivery in an approved environment.
8. Obtain explicit deployment approval and release a limited invited India pilot. Monitor crashes, delivery and request failures, support issues and capacity integrity; review outcomes before expansion.

Keep DAY_CI_ENABLED disabled or unset until included quota is verified or charges are approved. Current self-declaration policy does not verify adulthood. The historical OpenAPI remains frozen.

The profile-age fix was independently reviewed in source by a distinct Quality reviewer. It removes a fabricated age, clears stale account state and gates the connected screen until it matches the authenticated account. Android build and device verification are tracked separately. The reviewer noted that existing unit tests do not exercise the Compose binding guard or switching after a populated prior account.

## Isolated production draft

An offline factory draft remains unintegrated in `/workspace/day-pilot-create` (uncommitted `backend/day_backend/production.py` and `backend/tests/test_production.py`). Independent Quality and Security reviewers confirmed its actor fallback and known development-class corrections, but identified a remaining release blocker: concrete Google and WhatsApp adapter objects accept injected key fetchers, clocks and senders, and the candidate accepts unconfigured instances. The draft's 21 focused tests passed independently, but they do not establish trustworthy live providers or meet the task's startup configuration requirement. Do not deploy or integrate the draft until that finding is corrected and independently re-reviewed.
