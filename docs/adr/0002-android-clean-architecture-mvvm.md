# ADR 0002: Native Android with Clean Architecture and MVVM

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

The requested stack is Kotlin and Jetpack Compose. Authentication, connectivity, and plan conflicts need predictable state transitions and testable business behavior.

## Decision

Use native Compose presentation with AndroidX ViewModels, immutable observable state, user intents, and framework-free domain use cases/repository contracts. Data adapters implement those contracts. Dependency injection belongs in the app composition root. Organize by feature and layer; choose the final physical Gradle module granularity during authorized build setup.

## Alternatives

Putting network calls directly in composables makes lifecycle and retries difficult to reason about. A cross-platform framework conflicts with the native Android requirement. A strict event-store architecture adds persistence and event complexity beyond the first scope.

## Consequences

Transport models require explicit mapping. Additional modules may increase build configuration, so logical boundaries should be preserved without an excessive Gradle graph. ViewModels can be tested without rendering Compose. UI state never acts as the source of authorization or capacity truth.
