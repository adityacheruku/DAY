# ADR 0008: Persistent role-based engineering governance

Status: Approved for Phase 2A documentation scope by AP-001/AP-002/AP-003; implementation/runtime tooling remains unverified  
Date: 2026-11-23

## Context

Day needs repeatable, cost-conscious engineering across sessions. Phase 1 was a documentation proposal; new 18+/public-age/mobile-verification requirements conflict with parts of that proposal. A role name or model preference alone does not establish working automation.

## Decision

Use eight logical roles, bounded persisted task contracts, explicit file ownership, capability-based model routing, risk-based review, and evidence-backed completion. Manager owns shared phase/decision/task state. Human gates protect sensitive policy, data/exposure, identity expansion, domain changes, destructive operations, spending, production and scope.

Record current decisions separately from historical ADR proposals. Annotate stale identity/profile designs while freezing executable contracts in Phase 2A. Document blockers before dependent implementation. Build/test foundation is the proposed next phase and needs separate authorization.

## Alternatives and consequences

Conversation-only memory loses authority and findings across sessions. A single unrestricted worker weakens task boundaries and independent review. A custom scheduler or speculative framework adds cost before any need is measured. Repository Markdown provides maintainable continuity with little infrastructure, but humans/agents must follow the protocol; it is not automatic enforcement.

Use worktrees when Git supports them; the current checkout has no usable Git, so exclusive file scopes and manifests are the available fallback. Use a distinct reviewer where available; disclose weaker independence otherwise. Current verification must state exactly which delegation, routing, and checks occurred, without claiming savings or runtime readiness.
