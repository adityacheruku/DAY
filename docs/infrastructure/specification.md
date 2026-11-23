# Infrastructure specification

> Phase 2A reconciliation: [D-004 and D-022](../governance/decision-register.md) require private mobile verification for Google and OTP accounts. This infrastructure proposal does not yet specify that dependency. The 18+ assurance method remains unresolved and must not be replaced by OTP or inferred provider verification. No infrastructure, provider, or paid resource is configured here.

Design only: no IaC, containers, workflow files, service setup, resource provisioning, or deployment is included.

## Proposed topology

```mermaid
flowchart LR
    phone[Android app] -->|HTTPS 443| ingress[Managed TLS ingress and rate limits]
    ingress --> service[Private FastAPI container service]
    service -->|TLS 5432| db[(Private managed PostgreSQL)]
    service -->|Allowlisted HTTPS egress| google[Google identity public keys]
    secrets[Managed secret store] --> service
    service --> telemetry[Private logs and metrics]
    db --> backups[Encrypted backups and PITR]
    cleanup[Scheduled private maintenance job] --> db
```

Provider selection is open. The topology is a retained Phase 1 proposal and omits the now-approved mobile OTP requirement. OTP provider, supported countries, cost controls, private secret handling, and rate-limit design need reviewed specifications; no service or recurring spend is authorized. Prefer managed container hosting and managed PostgreSQL within one region. Staging and production require separate projects/accounts, databases, secrets, Google client configuration, and telemetry access. Production data must never be copied into development fixtures.

## Environment tiers and initial resource budgets

| Tier | API | PostgreSQL | Purpose |
| --- | --- | --- | --- |
| Local, future only | One process/container | Disposable PostgreSQL 17 with the patch and image from the [B06 toolchain baseline](../development/toolchain-baseline.md), synthetic data | Developer verification only after explicit Phase 2B authorization |
| Staging | One instance, 1 vCPU / 1 GiB | Managed 1–2 vCPU / 2–4 GiB, ≥20 GiB | Contract, restore, and load rehearsal |
| Production proposal | Two instances across failure zones, 1 vCPU / 1 GiB each; max 4 | HA managed 2 vCPU / 8 GiB, ≥50 GiB | Initial stated load envelope |

Budgets are planning values, not capacity guarantees. Start with one ASGI worker per API instance and a database pool of 5 plus at most 5 overflow connections per instance. With four API instances this is at most 40 API connections; budget another 10 for maintenance/operations, below a proposed database cap of 100. Any worker/replica change requires recalculating the bound.

Proposed request timeout: 15 s; database statement timeout: 5 s; lock timeout: 2 s; idle-in-transaction timeout: 10 s. Tune from staging evidence. No long-lived requests or websocket connections are required.

## Network and identity

- Only TLS ingress is public. API containers and PostgreSQL have no public inbound addresses; DB ingress accepts only service/maintenance identities on the private network.
- Require TLS with certificate verification for database connections. Encryption at rest uses managed keys; decide customer-managed key requirements at provider review.
- API uses a least-privilege database role without DDL rights. Migration identity is separate and short-lived. Cleanup can delete only designated expired records.
- Service identity can read its environment's secrets and emit telemetry. Humans use named accounts with MFA and audited access; no shared admin secrets in the repository.
- Allow Google public-key endpoint egress and required cloud APIs. Pin allowed token issuers/audiences, not Google's rotating signing keys. Cache keys within provider cache-control; unknown keys trigger one bounded refetch, then fail closed.
- Native Android has no browser CORS requirement. Default CORS denies browser origins; do not add wildcard credentials.

## Configuration inventory

| Setting | Classification | Requirement |
| --- | --- | --- |
| DAY_ENV | Non-secret | local/staging/production |
| DATABASE_URL | Secret | Environment-specific role, TLS enabled |
| GOOGLE_SERVER_CLIENT_ID | Public configuration | Expected ID-token audience, distinct by environment |
| GOOGLE_ALLOWED_CLIENT_IDS | Public configuration | Approved Android/server authorized-party clients |
| GOOGLE_ANDROID_PACKAGE_AND_CERTS | Public configuration | Future application ID and SHA-256 signing fingerprints registered with Google; no private signing key in app |
| ACCESS_TOKEN_ISSUER / AUDIENCE | Public configuration | Environment-specific Day values |
| ACCESS_TOKEN_SIGNING_KEY_REF | Secret reference | Asymmetric signing key, explicit algorithm allowlist and kid rotation |
| REFRESH_DIGEST_KEY_REF | Secret reference | Keyed refresh-secret digest, versioned |
| CURSOR_SIGNING_KEY_REF | Secret reference | Opaque cursor integrity, versioned |
| OTEL_EXPORTER_ENDPOINT | Internal configuration | Authenticated telemetry collector |
| LOG_LEVEL | Non-secret | Production info, no body/credential dumps |
| RETENTION_* | Policy configuration | Only after retention review; see database design |

There are no real values or environment files in this deliverable. Android APKs may contain client IDs but must contain no backend secret, Google client secret, database URL, or signing private key.

## Limits, monitoring, and operations

Initial edge limits: challenge/Google exchange 10 requests/minute/IP; refresh 30/minute/IP; authenticated reads 120/minute/user; general writes 30/minute/user; message posts 10/minute/user. Use edge IP controls plus application per-actor controls in PostgreSQL-backed fixed-window counters or a provider capability; implementation selection is deferred. Distributed counters must not rely on per-process memory. Revisit thresholds for carrier NAT and accessibility. Counters are ephemeral security metadata, not product records; keep them out of analytics.

Return 429 and Retry-After. Apply ingress payload caps, per-request deadlines, and bounded search query lengths. Plan locks should be short; a lock timeout maps to retryable 503, never an unprotected write.

Metrics: request rate/error/latency by route template, DB connection/lock saturation, pending migrations, authentication failures, refresh reuse, capacity conflicts, cleanup lag, and backup freshness. Do not label metrics with user IDs or plan IDs. Alert on sustained 5xx > 2% for 5 minutes with a traffic floor, p95 latency > 1 s for 10 minutes, connection use > 80%, failed backups, and unexpected auth-reuse spikes.

Internal liveness checks process health without Google/DB calls. Internal readiness checks schema compatibility and bounded DB reachability. Health endpoints disclose no configuration and are not part of the public product OpenAPI.

## Recovery and future delivery process

Proposed RPO ≤ 15 minutes and RTO ≤ 4 hours require managed point-in-time recovery, daily backups, 30-day retention, and quarterly restore rehearsals. They are recovery targets, not verified capabilities. Restore into an isolated environment, validate constraints/counts, apply deletion ledger requirements, rotate credentials as needed, then approve traffic restoration.

Future CI should validate documentation/contract, lint/test Kotlin and Python when they exist, scan dependencies/secrets, and build signed artifacts. Staging precedes production. Production promotion requires an explicit deployment authorization and compatible migration review. Use expand/contract migrations; take backups before destructive steps. App-store rollout must tolerate older clients through v1 compatibility. Rollback an API artifact only while its schema remains compatible; prefer a forward migration fix for destructive schema changes.

No CI workflow or deployment pipeline has been created in Phase 1.
