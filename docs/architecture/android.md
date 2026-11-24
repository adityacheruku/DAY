# Android architecture

> Phase 2A reconciliation: [D-002–D-004, D-020–D-022](../governance/decision-register.md) supersede conflicting identity/profile assumptions. Public profile attributes are name and age only; no photo or biometrics. This document retains proposed architecture and storage mechanisms, not authorization to implement screens or unresolved authentication/eligibility behavior.

## Stack and module boundaries

Proposed baseline: Kotlin, Jetpack Compose with Material 3, AndroidX ViewModel, coroutines and Flow, Hilt dependency injection, Retrofit/OkHttp transport, Kotlin serialization, Room for public cached data, and DataStore for non-sensitive preferences. The [B06 toolchain baseline](../development/toolchain-baseline.md) selects build versions and the SDK levels. The [B07 Android scaffold](../../android/README.md) provides a single app module and a static Day launcher. Its build evidence is recorded in the [B07 verification report](../development/reviews/b07-android.md).

Clean Architecture separates framework-free domain contracts and use cases from data repositories and Compose presentation. MVVM governs presentation: a ViewModel accepts user intents, invokes use cases, and exposes an immutable `StateFlow` of state. Compose renders state and sends events. Navigation effects and transient notices use an explicitly consumed effect mechanism; credentials never enter UI state or navigation arguments.

| Feature | Domain responsibilities | Data responsibilities | Presentation responsibilities |
| --- | --- | --- | --- |
| Identity | Sign-in, refresh/logout semantics | Credential Manager adapter, session repository | Account state and recoverable auth errors |
| Catalog | Search movies/theatres | Bounded remote search and Room cache | Query and selection state |
| Plans | Discover/create/edit/cancel; local time conversion | Plan repository, cursor queries, public summary cache | Filters and operation state |
| Participation | Request/decide/withdraw | Request repository; conflict decoding | Pending/approved/declined/withdrawn state |
| Coordination | Membership and discussion actions | Polling message repository; no persistent private cache initially | Read-only versus writable discussion state |

## Data flow

An intent goes from Compose to ViewModel to a use case and repository port, then to a network/cache adapter. The server returns an authoritative resource or typed error. The repository maps transport types to domain types; the ViewModel reduces the result to a new state. Capacity conflicts trigger a refreshed plan and actionable error state, not optimistic membership.

Only public catalog and plan-summary data may be stored in Room initially. A public summary contains no meetup note or guest identities. Private plan details and discussion remain in memory, are evicted on withdrawal/logout, and are refetched after lifecycle resume. A server 403/404 clears private state. Public summaries may remain visible as stale after cancellation until refreshed, but all actions depend on server checks.

## Credentials and lifecycle

The retained Google proposal uses Android Credential Manager, a server challenge, and a Google ID token; a Google access token must not become a Day API bearer token. It is not a complete onboarding flow: Google and mobile OTP login are approved, and every account must complete mobile verification. Revised flows must also address the unresolved 18+ assurance policy without treating self-reported age or OTP as proof. Do not implement the historical Google-only sequence (D-020–D-022).

Keep Day access tokens in memory. Store opaque refresh credentials using a Keystore-backed protected storage adapter with backup disabled; do not assume a deprecated convenience API or require biometric key access. Use one refresh operation at a time across concurrent HTTP calls. A rotation response replaces the saved credential atomically before pending calls resume. If refresh delivery is ambiguous, require reauthentication through an approved login flow once its design is reviewed; the former Google-only recovery assumption is superseded. Never retry an old refresh credential automatically.

Logout clears credentials, private state, cached per-account lists, and pending effects even when offline; server revocation is attempted while the token is available. Offline logout cannot guarantee server revocation, so access tokens remain short-lived and sessions can later expire. Do not persist Google ID tokens.

## Time, retries, and connectivity

- Internally use instants and explicit IANA zones, with `java.time` and desugaring if required by the eventual min SDK.
- Convert a chosen theatre-local date/time to an offset-bearing instant using that theatre's zone. Reject nonexistent daylight saving times; require explicit offset selection for ambiguous local times.
- Reuse a persisted operation ID for retries of plan/request/message creation within the 24-hour idempotency window. Do not regenerate it on recomposition. Do not retry after the window without explicit user intent and a refreshed resource list.
- Automatic retries are limited to safe GETs with bounded jitter/backoff and `Retry-After`. Authentication rotation is never transparently retried.
- Pause discussion polling when the app is backgrounded or the discussion is not being viewed. Poll around every 15 seconds while visible; reset/refresh membership on resume. Do not promise immediate delivery.
- Host plan edits send the latest version through If-Plan-Version. On 412, reload before offering a new edit. Join approval conflicts receive a domain conflict message and refresh.

Future tests should cover ViewModel transitions, token refresh concurrency, timezone ambiguity, stale membership eviction, and accessibility. This phase includes no screens or executable tests.
