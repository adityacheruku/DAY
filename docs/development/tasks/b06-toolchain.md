# B06 — Toolchain and version baseline

Objective: select a minimal, supported Android and backend build/test toolchain with dated evidence and checks for later scaffolding.

Authority: AP-006, user authorized B06 documentation, independent review, commit and push on 2026-11-23. Dependency: accepted Phase 2A/persistence baseline. Priority P1. Risk Medium. Manager owns integration and shared records. Moderate capability requested for research and independent review. Dispatch uses inherited execution.

| Assignment | Role | Only writable file in assigned worktree |
| --- | --- | --- |
| B06-A | Android | docs/development/research/b06-android.md |
| B06-B | Backend | docs/development/research/b06-backend.md |
| B06-I | Infrastructure | docs/development/research/b06-infrastructure.md |

Inputs: AGENTS, phase status, register, backlog, Android/backend architecture, infrastructure specification, official upstream documentation and artifact metadata. Each worker provides versions, compatibility and support evidence with URLs, tradeoffs, dependencies deferred, actual checks and limitations. Manager incorporates these into a single baseline specification. Infrastructure checks local tool availability, PostgreSQL lifecycle and reproducible patch/digest and environment selection guidance. Backend checks package metadata and test compatibility. Android checks the complete SDK/AGP/Gradle/JDK/Kotlin/Compose combination.

Workers may create one commit containing their assigned Markdown. Keep main and other worktrees untouched. No remote changes by workers, installs, scaffolds, CI, service provisioning, dependency manifests, frozen OpenAPI edits or product decisions. The distinct reviewer examines the integrated docs read-only and reports findings. Manager handles corrections, verifies Markdown links, doc-only diffs and frozen checksum, and pushes to the established private remote with a normal fast-forward. Completion requires review evidence, committed docs and remote SHA readback. B07–B12 and B01–B05 require separate authorization.

## Completion report

Done under AP-006. The Manager integrated the three scoped reports and closed the independent review finding by selecting CPython 3.12.16. The [specification](../toolchain-baseline.md) and [review evidence](../reviews/b06-toolchain.md) record execution identities, checks and limits. The next authorized action requires human selection of a build task.
