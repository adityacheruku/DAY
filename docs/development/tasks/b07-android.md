# B07 Android build scaffold

AP-007 authorizes B07 only from 93995706501b4f6145d71f269631338899703eb9, with B06 accepted. Manager owns governance, integration, evidence and PR. Medium risk and Moderate requested tier with inherited execution.

| Role | Worktree | Write ownership and acceptance |
| --- | --- | --- |
| Android | /workspace/day-b07-app | Only android/app/src/main/**. One ComponentActivity and static Material 3 Compose Day text with accessible semantics and safe insets. Provisional namespace com.day.scaffold. Kotlin application code. |
| Infrastructure | /workspace/day-b07-infra | Only android build and wrapper files, android/.gitignore and android/README.md. Single app module with the approved B06 Android versions including JDK and wrapper checksum. Use official artifacts, pinned dependencies and centralized repositories. Document setup and checks. |
| Quality | /workspace/day-b07 | Read-only tracked files. Define and attempt wrapper, resolution, build, test startup and static checks, using isolated temporary tooling/cache paths if needed. Report commands, task outcomes and limitations. |
| Independent Reviewer | /workspace/day-b07 | Read-only integrated candidate. Review toolchain, evidence, permissions, repository and wrapper security, dependency scope and architectural boundaries. Verify correction closure. |

Inputs are AGENTS, B06 baseline, Android architecture, phase status and backlog. Worker commits are confined to their owned paths, and workers may not push. Manager assembles a review candidate on the isolated B07 branch, resolves findings with owners, then publishes the reviewed PR. Record exact tool versions, checks and blockers. Production signing, product features, backend, frozen contract, CI and B08–B12 are outside scope.

## Handoff

Android and Infrastructure delivered disjoint commits. Quality built the integrated source and a distinct read-only reviewer accepted the candidate and evidence. See the [executed checks and review disposition](../reviews/b07-android.md). The B07 branch is ready for the reviewed PR to main.
