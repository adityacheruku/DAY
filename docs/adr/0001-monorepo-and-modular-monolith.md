# ADR 0001: Monorepo and FastAPI modular monolith

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Day needs a native Android client and Python backend with one shared understanding of plans, membership, and capacity. Initial traffic and team size do not justify distributed ownership of joins and plans.

## Decision

Keep architecture, future Android project, future backend project, and future infrastructure in one repository. Build the backend as one FastAPI deployable organized into Clean Architecture modules. PostgreSQL is the shared transactional boundary; transport schemas, domain models, and persistence rows remain separate.

## Alternatives

Microservices would allow independent scaling but require cross-service capacity consistency and more operations. Separate repositories would separate release permissions but increase contract drift at this stage. A single undifferentiated backend package is simpler initially but weakens domain boundaries.

## Consequences

Plan and participation changes can commit atomically. Backend modules release together. Repository ownership and boundary checks will be needed as implementation grows. Future services can be extracted only after measured scaling or organizational needs justify it.

Implementation authorization is not part of this decision.
