# Day engineering instructions

## Authorization and entry protocol

Phase 2A and B01-S1 are accepted. AP-017 adopts milestone development and authorizes the reviewed PR #9 conditional merge plus preparation of the **B01 Domain Core consolidated contract only**. No S2/S3/S4 implementation is authorized until human approval of that batch contract.

At session start read only this file, [current phase status](docs/governance/phase-status.md), [decision register](docs/governance/decision-register.md), [active milestone plan](docs/development/milestones/b01-domain-core.md), and relevant domain specifications linked there. Check current Git state/remotes and pending gates. Read historical evidence only to resolve a concrete question. Current authorization overrides historical preparation limits within its exact scope.

Keep `docs/api/openapi.yaml` frozen byte-for-byte. Keep DAY_CI_ENABLED disabled or unset and do not dispatch without verified included quota or spending approval. Preserve history, verify private visibility before publication, never force-push, and never log/store tokens in URLs/files. Authentication, UI, persistence, migrations and API endpoints are outside this domain milestone.

## Confirmed product requirements

- Day: native Android, Kotlin, Jetpack Compose, Material 3 direction, Clean Architecture and MVVM; Python FastAPI and PostgreSQL.
- Minimum age 18+. Self-reported age, Google sign-in, and mobile OTP do not prove adulthood. The assurance method remains unresolved; do not invent verification or collect DOB/documents.
- Publicly visible profile attributes are name and age only. Technical IDs and meetup fields are not additional displayed profile attributes. Mobile numbers, Google subjects, verification details, and session data stay private.
- Google sign-in and mobile OTP login; every account, including Google users, must have verified mobile access. Providers, account-linking/recovery rules, eligibility evidence, and revised wire/data designs remain unresolved.
- No profile photographs, facial recognition, face verification, biometric onboarding, gender inference, or extra personal information without applicable approval.
- Users create meetup posts, express interest, and organizers approve/decline. Simple minimal UI; no ticket booking, payments, or advanced matching in MVP 0.1.

## Orchestration and ownership

Use the eight logical roles in [agent handbook](docs/agents/README.md). They are reusable instructions, not continuously running agents. Manager decomposes work, owns shared state, integrates changes, and requests review; suitable workers implement assigned scope.

Manager decomposes each approved milestone into 3–5 bounded tasks. Persist concise task contracts as sections of the single milestone plan using the fields in [task template](docs/agents/task-template.md); no separate repeated worker reports required. Reuse existing roles and [delegation protocol](docs/agents/delegation-protocol.md). Workers cannot expand scope or grant approvals.

Use isolated branches/worktrees, exact exclusive file ownership, and at most two concurrent implementation workers. Manager alone edits shared governance and integration records; serialize ownership transfers and corrections. Workers return concise messages with commit, changed paths, checks/results and blockers; Manager records material evidence once in the milestone completion report.

Run focused tests after each task and integration tests after combining changes. Use independent risk-based review, with specialist/architecture review for high-risk invariants. Correct all blocking findings and recheck affected behavior. Submit one reviewed integration PR for human acceptance per approved milestone. After batch approval, continue all reviewed tasks within its boundary without intermediate human approvals; pause only affected work for missing authority or new sensitive decisions.

Maintain one concise milestone plan, the existing decision register as decision log, and one completion report. End with a short summary of completed work, test results, review findings, blockers and PR link. Implementation and merge authority remain distinct.

Route using [model policy](docs/agents/model-routing.md). Discover supported models each session; record requested tier, execution identity, and actual model only when exposed. Never invent model names, cost savings, independent review, or successful routing. Escalate for risk, complexity, or two unsuccessful corrective attempts.

Low-risk work needs Manager review and relevant checks. Medium risk needs independent review and integration verification. High risk needs specialist and architecture review, with human approval when a listed gate applies. Implementers cannot silently approve their own work. Disclose limited independence if only a separate review pass is possible.

## Architecture and decision boundaries

Preserve existing proposals without silently approving or replacing them. The [decision register](docs/governance/decision-register.md) records Approved, Proposed, Deferred, Blocked, and Superseded items and their authority. Revised requirements override the specifically conflicting Phase 1 clauses; other proposals remain proposed.

Domain/use-case logic must remain independent of Android/Compose, FastAPI, ORM, and transport models. Presentation depends on domain ports; adapters implement them. Keep server authorization authoritative. Preserve approved B01 capacity rules, plan/request lock order, and UTC instants, along with the proposed theatre IANA timezone handling; obtain approval before changing critical domain invariants.

OpenAPI and database design remain useful historical technical references, but their identity/profile portions conflict with approved requirements and are **not implementation-ready**. Read their reconciliation notices and decision IDs. Do not implement against unresolved conflicting specifications.

## Approvals and session exit

Follow [approval gates](docs/governance/approval-gates.md). Do not re-request approval already explicit in the session/register. Stop only the dependent action; continue independent authorized work. Paid recurring infrastructure, production deployment, destructive migration, protected policy/exposure/identity changes, and MVP expansion require their listed approvals.

After meaningful changes run focused checks and record evidence and limitations. Never log credentials or personal content. At session end Manager updates backlog, findings, blockers, approval references, and phase status. Read back delivered files. Distinguish local saved files from commits, remote connectivity, durable backups, and verified runtime behavior. Conversation history alone is not project memory.
