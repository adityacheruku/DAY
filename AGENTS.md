# Day engineering instructions

## Authorization and entry protocol

Current authorization is **Phase 2A: documentation-only engineering foundation**. Read [phase status](docs/governance/phase-status.md), [decision register](docs/governance/decision-register.md), and [task backlog](docs/development/task-backlog.md) before work. Inspect recent Git changes if Git exists; otherwise use the recorded file-hash baseline and task ownership. Identify pending approvals and blockers, then resume only authorized tasks.

The user approved Phase 2A and its conditions on 2026-11-23. This permits role/governance documents, templates, reconciliation annotations, review records, and a proposed Phase 2B backlog. It does not approve Phase 1 proposals in bulk. Stop for human review when Phase 2A is complete. **Phase 2B is not authorized.**

Do not implement features, Compose screens, FastAPI endpoints, source/build scaffolds, database migrations, live authentication, infrastructure, CI configuration, or deployments in this phase. Do not modify executable/declarative contracts: `docs/api/openapi.yaml` is frozen byte-for-byte. Mark conflicts in surrounding Markdown and block dependent implementation instead. Do not initialize Git, commit, push, or claim remote persistence in Phase 2A.

## Confirmed product requirements

- Day: native Android, Kotlin, Jetpack Compose, Material 3 direction, Clean Architecture and MVVM; Python FastAPI and PostgreSQL.
- Minimum age 18+. Self-reported age, Google sign-in, and mobile OTP do not prove adulthood. The assurance method remains unresolved; do not invent verification or collect DOB/documents.
- Publicly visible profile attributes are name and age only. Technical IDs and meetup fields are not additional displayed profile attributes. Mobile numbers, Google subjects, verification details, and session data stay private.
- Google sign-in and mobile OTP login; every account, including Google users, must have verified mobile access. Providers, account-linking/recovery rules, eligibility evidence, and revised wire/data designs remain unresolved.
- No profile photographs, facial recognition, face verification, biometric onboarding, gender inference, or extra personal information without applicable approval.
- Users create meetup posts, express interest, and organizers approve/decline. Simple minimal UI; no ticket booking, payments, or advanced matching in MVP 0.1.

## Orchestration and ownership

Use the eight logical roles in [agent handbook](docs/agents/README.md). They are reusable instructions, not continuously running agents. Manager decomposes work, owns shared state, integrates changes, and requests review; suitable workers implement assigned scope.

Every delegated assignment needs a persisted [task contract](docs/agents/task-template.md): one responsibility, input references, dependencies, allowed/restricted files, expected output, acceptance criteria, checks, risk, approval IDs, and completion condition. Follow [delegation protocol](docs/agents/delegation-protocol.md). Workers may not expand scope or grant approvals.

Default to one worker, at most two concurrent workers with disjoint file ownership. Prefer isolated branches/worktrees when supported. In this checkout Git is unavailable: serialize shared-file changes and compare content manifests. Manager alone edits phase status, decision register, backlog, and shared integration records. Workers may write only assigned files and their assigned completion record.

Route using [model policy](docs/agents/model-routing.md). Discover supported models each session; record requested tier, execution identity, and actual model only when exposed. Never invent model names, cost savings, independent review, or successful routing. Escalate for risk, complexity, or two unsuccessful corrective attempts.

Low-risk work needs Manager review and relevant checks. Medium risk needs independent review and integration verification. High risk needs specialist and architecture review, with human approval when a listed gate applies. Implementers cannot silently approve their own work. Disclose limited independence if only a separate review pass is possible.

## Architecture and decision boundaries

Preserve existing proposals without silently approving or replacing them. The [decision register](docs/governance/decision-register.md) records Approved, Proposed, Deferred, Blocked, and Superseded items and their authority. Revised requirements override the specifically conflicting Phase 1 clauses; other proposals remain proposed.

Domain/use-case logic must remain independent of Android/Compose, FastAPI, ORM, and transport models. Presentation depends on domain ports; adapters implement them. Keep server authorization authoritative. Preserve proposed capacity correctness, plan/request lock order, UTC instants, and theatre IANA timezone handling; obtain approval before changing critical domain invariants.

OpenAPI and database design remain useful historical technical references, but their identity/profile portions conflict with approved requirements and are **not implementation-ready**. Read their reconciliation notices and decision IDs. Do not implement against unresolved conflicting specifications.

## Approvals and session exit

Follow [approval gates](docs/governance/approval-gates.md). Do not re-request approval already explicit in the session/register. Stop only the dependent action; continue independent authorized work. Paid recurring infrastructure, production deployment, destructive migration, protected policy/exposure/identity changes, and MVP expansion require their listed approvals.

After meaningful changes run focused checks and record evidence and limitations. Never log credentials or personal content. At session end Manager updates backlog, findings, blockers, approval references, and phase status. Read back delivered files. Distinguish local saved files from commits, remote connectivity, durable backups, and verified runtime behavior. Conversation history alone is not project memory.
