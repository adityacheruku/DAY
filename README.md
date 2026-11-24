# Day

Day is a planned native Android movie companion app. A host creates a plan for a movie, theatre, date, time, and number of companions. Other people discover plans, request to join, and coordinate an approved visit.

**Phase 2A and the repository persistence milestone are human-accepted.** B07 is accepted and merged. B08 is accepted and merged. AP-009 authorizes the B09 disposable PostgreSQL test harness.

## Technology direction

- Android: Kotlin, Jetpack Compose, MVVM, unidirectional state flow, and Clean Architecture.
- Backend: Python, FastAPI, a modular monolith, and Clean Architecture.
- Persistence: PostgreSQL as the source of truth.
- Identity requirements: Google sign-in and mobile OTP login, with private mobile verification mandatory for every account, including Google users. Design revisions remain blocked pending reviewed decisions.
- Eligibility/profile: minimum age 18+; name and age are the only public profile attributes. No age-assurance method is approved, and Google/OTP/self-reported age does not establish adulthood.
- Excluded: facial recognition, face verification, biometric onboarding, payments, ticket booking, and seat reservations.

## Read first

Start with [AGENTS.md](AGENTS.md), [current phase](docs/governance/phase-status.md), [decisions](docs/governance/decision-register.md), and [backlog](docs/development/task-backlog.md). Use the [agent handbook](docs/agents/README.md), [approval gates](docs/governance/approval-gates.md), and [Phase 2A validation](docs/development/reviews/2a-validation.md) for work and handoff evidence.

Phase 2A was human-accepted after two [independent completed-document reviews](docs/development/reviews/2a-independent-review.md). The accepted [persistence and smoke-test evidence](docs/development/reviews/persistence-and-smoke.md) records the private repository and orchestration exercise. The [B06 toolchain baseline](docs/development/toolchain-baseline.md) records the versions used by the [B07 Android scaffold](android/README.md) and the [B08 Python scaffold and B09 test harness](backend/README.md).

1. [Scope and assumptions](docs/product/scope.md)
2. [Requirements and acceptance scenarios](docs/product/requirements.md)
3. [Architecture and planned repository layout](docs/architecture/overview.md)
4. [Android design](docs/architecture/android.md) and [backend design](docs/architecture/backend.md)
5. [Domain workflows](docs/architecture/workflows.md) and [Mermaid diagrams](docs/architecture/diagrams.md)
6. [Database design](docs/data/database-design.md)
7. [API conventions](docs/api/conventions.md) and [OpenAPI contract](docs/api/openapi.yaml)
8. [Infrastructure specification](docs/infrastructure/specification.md), [security](docs/security/privacy-and-security.md), and [verification strategy](docs/quality/verification.md)
9. [Architectural decision records](docs/adr/README.md) and [review gate](docs/review/phase-1-review.md)

Specifications do not assert that anything is built, runtime-tested, or provisioned. The register distinguishes approved requirements from proposed/deferred/blocked decisions. Frozen OpenAPI identity/profile portions conflict with revised requirements; do not implement those historical sections until replacement designs are reviewed and authorized.

## Repository boundaries

The project contains the B07 Android scaffold, the B08 Python scaffold, the opt-in B09 PostgreSQL test harness, engineering documentation and a frozen declarative API contract. Infrastructure remains a specification. Files are saved locally at `/workspace/Day` and the exact accepted 49-file baseline is committed locally. Private [GitHub persistence](https://github.com/adityacheruku/DAY) and the accepted baseline tag were verified after the user updated access. The [session-entry checklist](docs/development/session-entry-checklist.md) is the reviewed smoke-test output. Remote publication is evidence from current checks, not a guarantee of future retention. No managed-environment rename is claimed. See [AGENTS.md](AGENTS.md) for work constraints.
