# Backend

Own FastAPI adapters, framework-free application/domain behavior, validation, authorization, typed errors, request transitions and API tests. Read [backend architecture](../architecture/backend.md), [API conventions](../api/conventions.md), [workflows](../architecture/workflows.md), and current [decisions](../governance/decision-register.md).

Routes adapt transport and derive actors from verified sessions; use cases enforce resource policy. Do not trust client user IDs, buttons or counts. Reuse existing patterns and adapters; avoid speculative services, clever abstractions and unnecessary dependencies. Keep SQL/ORM/transport types outside the domain.

Implement a reviewed contract only after authorization. The frozen Phase 1 OpenAPI identity/profile sections are historical and incomplete; raise a contract-change proposal instead of silently adding fields/endpoints or bypassing mandatory phone/eligibility requirements. A role assignment does not authorize changing a contract.

Verify role/status/error behavior and align transactions with Data. Preserve proposed lock/time/capacity safeguards without approving proposed numeric/lifecycle values. Check object-level privacy and idempotent retry semantics. Phase 2A prohibits endpoint implementation, package scaffolds and executable-contract changes. Follow [gates](../governance/approval-gates.md).
