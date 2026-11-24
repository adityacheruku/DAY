# Day engineering instructions

## Authorization and entry protocol

Phase 2A is **complete and human-accepted**. Current authorization is **B01-S1 framework-free implementation, tests, independent review and unmerged PR**, AP-015. Read [phase status](docs/governance/phase-status.md), [decision register](docs/governance/decision-register.md), and [task backlog](docs/development/task-backlog.md) before work. Inspect recent Git changes, remotes and actual access; use a manifest fallback only where Git is unavailable. Identify pending approvals and blockers, then resume only authorized tasks.

The user accepted the eight-role foundation and Phase 2A handoff on 2026-11-23, then authorized Git/GitHub verification, a private remote, commits of the complete baseline, one bounded documentation worker/reviewer test, and evidence/state updates. This does not approve Phase 1 product proposals in bulk. The user accepted the persistence and smoke-test milestone and authorized B06 toolchain documentation, independent review and publication. The user accepted B06 and authorized the B07 Android scaffold and reviewed PR. The user accepted B07, authorized the exact PR #1 merge, and authorized the B08 backend scaffold and reviewed PR. The user accepted B08 and authorized its conditional merge and the B09 disposable PostgreSQL test harness. The user accepted B09, approved the conditional PR #3 merge and authorized B10 CI preparation and review. The user accepted B10 and approved its exact-head PR merge and B11 only. The user accepted B11, approved its exact-head merge, and authorized the B12 integration review only. The user accepted and authorized the conditional B12 documentation merge and B01 design review only. Subsequent work requires separate authorization.

B01-1 through B01-7 are approved. AP-015 explicitly authorizes the [B01-S1 implementation contract](docs/development/tasks/b01-s1-implementation.md) against reviewed proposal commit a8d256c. Executable edits are limited to the request transition module and its unit tests. Update governance and review evidence; stop for human acceptance before merging. Product routes, domain tables, migrations, authentication and deployment remain outside scope. Keep DAY_CI_ENABLED disabled or unset and do not dispatch without verified included quota or explicit spending approval. Do not modify executable/declarative contracts: `docs/api/openapi.yaml` is frozen byte-for-byte. Mark conflicts in surrounding Markdown and block dependent implementation instead. AP-005 through AP-014 supersede the earlier Phase 2A no-Git restriction within their named scopes: preserve files/history, verify private visibility before publishing, never force-push or overwrite existing remote content, and report actual access failures. No token may be logged or stored in repository URLs/files.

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

Default to one worker, at most two concurrent workers with disjoint file ownership. Use isolated branches/worktrees when supported; local Git now exists, and verify isolation before work. Serialize shared-file changes. Manager alone edits phase status, decision register, backlog, and shared integration records. Workers may write only assigned files and their assigned completion record, and may commit only when their contract explicitly authorizes it.

Route using [model policy](docs/agents/model-routing.md). Discover supported models each session; record requested tier, execution identity, and actual model only when exposed. Never invent model names, cost savings, independent review, or successful routing. Escalate for risk, complexity, or two unsuccessful corrective attempts.

Low-risk work needs Manager review and relevant checks. Medium risk needs independent review and integration verification. High risk needs specialist and architecture review, with human approval when a listed gate applies. Implementers cannot silently approve their own work. Disclose limited independence if only a separate review pass is possible.

## Architecture and decision boundaries

Preserve existing proposals without silently approving or replacing them. The [decision register](docs/governance/decision-register.md) records Approved, Proposed, Deferred, Blocked, and Superseded items and their authority. Revised requirements override the specifically conflicting Phase 1 clauses; other proposals remain proposed.

Domain/use-case logic must remain independent of Android/Compose, FastAPI, ORM, and transport models. Presentation depends on domain ports; adapters implement them. Keep server authorization authoritative. Preserve approved B01 capacity rules, plan/request lock order, and UTC instants, along with the proposed theatre IANA timezone handling; obtain approval before changing critical domain invariants.

OpenAPI and database design remain useful historical technical references, but their identity/profile portions conflict with approved requirements and are **not implementation-ready**. Read their reconciliation notices and decision IDs. Do not implement against unresolved conflicting specifications.

## Approvals and session exit

Follow [approval gates](docs/governance/approval-gates.md). Do not re-request approval already explicit in the session/register. Stop only the dependent action; continue independent authorized work. Paid recurring infrastructure, production deployment, destructive migration, protected policy/exposure/identity changes, and MVP expansion require their listed approvals.

After meaningful changes run focused checks and record evidence and limitations. Never log credentials or personal content. At session end Manager updates backlog, findings, blockers, approval references, and phase status. Read back delivered files. Distinguish local saved files from commits, remote connectivity, durable backups, and verified runtime behavior. Conversation history alone is not project memory.
