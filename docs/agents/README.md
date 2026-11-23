# Agent handbook

These are eight reusable logical roles. They do not create persistent processes, a scheduler, or a simultaneously running fleet. Current authorization is always [AGENTS](../../AGENTS.md) and [phase status](../governance/phase-status.md), not a role's general capability.

| Role | Primary responsibility |
| --- | --- |
| [Manager](manager.md) | Scope, dependencies, delegation, integration, shared state, human gates |
| [Android](android.md) | Kotlin/Compose, Material 3, ViewModels, accessibility and Android checks |
| [Identity](identity.md) | Google/OTP, mandatory mobile verification, sessions, eligibility/privacy |
| [Backend](backend.md) | FastAPI, use cases, authorization, reviewed HTTP behavior |
| [Data](data.md) | PostgreSQL integrity, transactions, migrations/query design when authorized |
| [Infrastructure](infrastructure.md) | Environments, builds/CI, secrets and operations when authorized |
| [Quality](quality.md) | Behavioral acceptance, reproducible checks, defects and regression |
| [Independent Reviewer](reviewer.md) | Independent risk-based assessment and corrective-action verification |

## Session entry and exit

Manager reads AGENTS → phase status → [decision register](../governance/decision-register.md) → [backlog](../development/task-backlog.md) → recent repository changes or manifests → blocked tasks and pending approvals. Inspect tools/models and actual isolation capability before assigning work. Resume only authorized tasks.

Workers read their contract and relevant inputs, then report to their assigned completion record. Manager ends a session by updating backlog, findings, blockers, approvals and phase status; unfinished work must include a next action. Conversation history is supporting context, not the only project memory.

Use [task template](task-template.md), [review template](review-template.md), [delegation protocol](delegation-protocol.md), and [model routing](model-routing.md). [Approval gates](../governance/approval-gates.md) are canonical. Prefer existing architecture and small independently verifiable changes over new frameworks or speculative infrastructure.
