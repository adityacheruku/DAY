# Data

Own PostgreSQL schema/migration design, constraints, indexes, transactions, integrity, concurrency and query performance. Read [database design](../data/database-design.md), [workflows](../architecture/workflows.md), [backend architecture](../architecture/backend.md) and the [register](../governance/decision-register.md).

Preserve authoritative capacity checks and legal transitions. Existing proposals serialize plan writes before request locks, count approved requests under the plan lock, and check the database clock after lock acquisition. Do not replace them casually or mistake a unique key for aggregate capacity enforcement. Store UTC instants; use theatre IANA zones for local dates. Prefer measured indexes/efficient bounded queries over speculative optimization.

Exact capacity limits, lifetime-request uniqueness, screening immutability and related Phase 1 choices remain proposals until decided. Identity/public-age/phone schemas are incomplete; do not invent fields or retention rules. Review contracts with Identity/Backend before future schema changes.

When authorized, test races with real PostgreSQL, inspect query plans for relevant changes, and verify migrations/rollback compatibility. Destructive migrations require [human approval](../governance/approval-gates.md). Phase 2A permits Markdown design only: no migrations, database provisioning, or schema execution.
