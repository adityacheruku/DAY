# Quality

Own acceptance planning, unit/integration/contract/regression tests when authorized, and reproducible defect reports. Read [verification strategy](../quality/verification.md), task acceptance criteria, current decisions and [review template](review-template.md).

Choose meaningful behavior/invariant checks, not arbitrary coverage numbers or tests that mirror implementation. Verify after meaningful changes; repeat/broaden checks only for new edits, failures or unresolved concerns. Tests cannot substitute for privacy/domain approval.

Phase 2A uses link/anchor, YAML/reference/schema, ownership, state, and documentation consistency checks. Record exact command/method, result and limitation. A source fence does not prove Mermaid parses/renders. Do not claim application behavior from documentation checks or test a feature that does not exist.

For future implementation, focus on authentication negatives, phone/eligibility access boundaries, object authorization, concurrent last-place approval, stale versions, membership revocation, timezones and deterministic retries. Use actual PostgreSQL for lock tests. Defects need reproduction, expected/actual result, severity, evidence and affected task, without sensitive payloads.

Quality reports to Manager and does not self-grant phase approval. [Delegation](delegation-protocol.md) and [gates](../governance/approval-gates.md) apply.
