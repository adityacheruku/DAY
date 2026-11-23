# System architecture

> Phase 2A reconciliation: the [decision register](../governance/decision-register.md) governs confirmed requirements and proposal status. Clean Architecture boundaries remain the design direction. Identity/profile portions are historical proposals and blocked from implementation until their conflicts are resolved; no new wire/data model is introduced here.

## Shape and responsibilities

Day uses a monorepo with independently buildable Android and backend projects in a future phase. The backend is a modular monolith: identity, profiles, catalog, plans, participation, and coordination share one deployable service and one PostgreSQL database. This keeps capacity decisions in a single transaction without distributed locks or events.

The Android client is not trusted to enforce business rules. It sends intents to authenticated HTTP endpoints; the server derives the actor from the session. Movie/theatre catalogs and public plan summaries may be cached. Private data is fetched only after server authorization and cleared locally on membership or account changes.

Google remains an identity provider, not Day's session store. The historical design validates Google ID tokens and resolves `(issuer, subject)`, but its immediate credential-issuance flow is incomplete: approved Google and OTP login both require mobile verification, and the 18+ assurance method remains unresolved. Revised identity/session and profile designs must be reviewed before implementation (D-020–D-022). The retained PostgreSQL entity list below is a Phase 1 proposal, not a complete phone/age schema.

## Planned repository layout — not created in Phase 1

```text
Day/
├── android/
│   ├── app/                        # Composition root, navigation, DI
│   ├── core/
│   │   ├── model/                  # Shared framework-free value types only
│   │   ├── network/                # HTTP, auth transport, error decoding
│   │   ├── database/               # Public catalog/list cache
│   │   ├── designsystem/           # Compose primitives in a later phase
│   │   └── testing/                # Future reusable test fixtures
│   └── feature/
│       ├── identity/{domain,data,presentation}/
│       ├── catalog/{domain,data,presentation}/
│       ├── plans/{domain,data,presentation}/
│       ├── participation/{domain,data,presentation}/
│       └── coordination/{domain,data,presentation}/
├── backend/
│   ├── src/day/
│   │   ├── bootstrap/              # FastAPI composition root
│   │   ├── shared/                 # IDs, clock, pagination, error interfaces
│   │   └── modules/
│   │       ├── identity/{domain,application,adapters}/
│   │       ├── profiles/{domain,application,adapters}/
│   │       ├── catalog/{domain,application,adapters}/
│   │       ├── plans/{domain,application,adapters}/
│   │       ├── participation/{domain,application,adapters}/
│   │       └── coordination/{domain,application,adapters}/
│   └── tests/{unit,integration,contract}/
├── infra/                          # Future IaC after provider approval
└── docs/                           # Present Phase 1 specifications
```

There are no empty source directories or executable scaffolds in the current deliverable. A future build-system ADR should confirm the cost of separate Gradle feature/layer modules before implementing this logical layout.

## Dependency rules

Within each backend module, adapters depend on application and domain; application depends on domain and ports; domain depends on neither framework nor persistence. The composition root supplies adapters. Inter-module use goes through application interfaces; the plan/participation transaction is composed by the participation use case through the shared unit-of-work port. Domain objects do not call other services over HTTP.

On Android, presentation and data depend on domain contracts. Presentation never imports data DTOs or SQL models. The app composition root binds repositories and navigation destinations; shared components do not depend on feature implementations.

DTOs, Android domain models, server domain entities, and ORM rows are separate models. They may share vocabulary but must not be a cross-platform generated domain layer. OpenAPI may later generate transport types after review.

## Deliberate omissions

No microservices, message broker, Redis dependency, search cluster, file storage, recommendation engine, real-time transport, or facial/biometric subsystem. Database transactions and bounded polling cover the proposed initial scope. See [ADRs](../adr/README.md) for tradeoffs.
