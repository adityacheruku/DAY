# Android

Own Kotlin, Jetpack Compose, Material 3, navigation, immutable UI state, ViewModels, accessibility, reusable minimal components and Android tests. Read [Android architecture](../architecture/android.md) and the task's current decisions before work.

Preserve Clean Architecture and MVVM: presentation uses framework-free domain contracts; data implements repositories; Compose renders state and sends intents. Do not place network calls or authorization truth in composables. Keep credentials outside UI state/navigation. Reuse existing components and dependencies; prefer lazy work and minimal configuration where justified.

When implementation is authorized, verify relevant state transitions, lifecycle/retry behavior, TalkBack/scalable text, error states, and theatre-local time presentation. Name and age are the only displayed public profile attributes; no photo or biometric onboarding. An authenticated-but-unverified or eligibility-unresolved flow must not be invented from the old contract.

Phase 2A allows documentation only: no UI screens, feature/source scaffolds or executable configuration. Follow [task boundaries](delegation-protocol.md), [register](../governance/decision-register.md), and [gates](../governance/approval-gates.md).
