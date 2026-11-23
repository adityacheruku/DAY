# Architectural decision records

Records 0001–0007 remain **Proposed for Phase 1 review**, with specific superseded clauses noted in 0004/0007 and the [decision register](../governance/decision-register.md). ADR 0008 records the approved Phase 2A documentation/governance scope. No status here authorizes implementation or deployment.

| ADR | Decision |
| --- | --- |
| [0001](0001-monorepo-and-modular-monolith.md) | Monorepo and FastAPI modular monolith |
| [0002](0002-android-clean-architecture-mvvm.md) | Native Kotlin/Compose with Clean Architecture and MVVM |
| [0003](0003-postgresql-and-concurrency.md) | PostgreSQL transactions and serialized capacity decisions |
| [0004](0004-google-identity-and-day-sessions.md) | Google identity exchange and independent Day sessions |
| [0005](0005-time-and-plan-lifecycle.md) | UTC instants, theatre zones, immutable screening details |
| [0006](0006-http-contract-and-retries.md) | Contract-first REST, version preconditions, bounded retries |
| [0007](0007-private-coordination-and-minimal-data.md) | Member-only polling discussion and data minimization |
| [0008](0008-persistent-agent-governance.md) | Persistent role-based engineering governance and evidence |

When a decision changes, add a superseding record and mark the earlier record superseded. Once review approves a decision, update its status with the approval context without implying authorization for any work outside that approval.
