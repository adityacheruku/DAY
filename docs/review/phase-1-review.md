# Phase 1 review gate

> Historical Phase 1 record, retained with its original checklist and verification evidence. Subsequent authorization approves Phase 2A documentation/governance only; Phase 2B is not authorized. The 18+ policy, name+age-only public profile, Google+OTP login, and mandatory private phone verification are now confirmed, superseding only their conflicting older clauses. The [decision register](../governance/decision-register.md) and [phase status](../governance/phase-status.md) govern current state. Existing identity/profile contracts are blocked from implementation pending D-020–D-022; unchecked Phase 1 proposals are not approved by this notice.

## Deliverable boundary

This repository is a proposed architecture, not a runnable application. It contains no application source, Android screens, backend implementation, migrations, deployment configuration, or provisioned resources. No Phase 2 work is authorized by this document.

## Review checklist

- [ ] Confirm movie meetup scope, one guest per request, and capacity excluding the host.
- [ ] Confirm proposed capacity limit 1–10 and one lifetime request per guest/plan.
- [ ] Confirm immutable movie/theatre/start time and read-only behavior from the start instant.
- [ ] Confirm public host/venue visibility and private guest list, meetup note, and discussion.
- [ ] Confirm Google sign-in plan and the exclusion of all facial/biometric onboarding.
- [ ] Review Clean Architecture boundaries, Android MVVM state ownership, and modular-monolith tradeoffs.
- [ ] Review request state transitions, locks, time checks, retries, and version preconditions.
- [ ] Review OpenAPI shapes, pagination, role policies, and error semantics against the data design.
- [ ] Review infrastructure sizing, proposed recovery targets, and secret/session lifecycle.
- [ ] Resolve or explicitly defer the items below with an owner and target phase.
- [ ] Provide explicit subsequent authorization before any implementation begins.

## Decisions and dependencies still open

| Item | Needed before | Proposed handling |
| --- | --- | --- |
| Launch geography and adults-only policy | Final product contract / release | Product/legal review; do not infer biometric age checks |
| Movie/theatre source and license | Catalog implementation | Select curated source, import ownership, update process, attribution requirements |
| Whether showtimes are manually entered | Final product contract | Current design accepts host-entered time and makes no showtime guarantee |
| Android min/target SDK, application ID, exact library versions | Build setup | Compatibility and support review; select current supported versions |
| Physical Gradle module granularity | Build setup | Preserve documented logical boundaries; balance build complexity |
| Google OAuth clients, authorized-party rules, signing certificates | Identity implementation | Register separate staging/production configuration |
| Cloud provider, region, DNS ownership, budget | Infrastructure implementation | Map provider-neutral topology to managed services |
| Rate-limit service/counter implementation | Infrastructure implementation | Provider edge controls plus durable per-actor limits; no process-local enforcement |
| Account deletion/export, disabled-host behavior, retention/legal hold | Public release; may change data design | Define deletion/anonymization, restoration ledger, and operational responsibilities |
| Moderation, reporting, blocking, appeals, incident response | Public release; may change scope/contract | Establish enforceable social-safety operations without biometric systems |
| Accessibility and localization requirements | UI implementation | Confirm languages, locale date formatting, and accessibility acceptance |
| Measured load and recovery outcomes | Public release | Staging concurrency/load tests and isolated restore rehearsal |

These open items are not approvals or instructions to build features now. Architecture review may change the proposed first implementation scope. Update affected specifications and ADRs before a later implementation starts.

## Verification record

Static checks performed on 2026-11-23:

- 24 files, restricted to Markdown documentation and one declarative YAML contract; no application, build, migration, or deployment files.
- 30 local Markdown links resolved; code fences balanced; eight Mermaid source diagrams found.
- OpenAPI YAML parsed with duplicate-key rejection; 21 unique operations and 139 local references resolved.
- 25 component schemas checked with the JSON Schema 2020-12 meta-validator.
- Path parameters, required headers, authentication declarations, success/problem responses, strict request objects, and non-null discussion polling cursors checked for structural consistency.
- Domain review aligned request lifecycle, capacity locking, version preconditions, private projections, and monotonic discussion sequencing across specifications.

A full OpenAPI meta-validator and Mermaid renderer were not available locally. Mermaid rendering, application/runtime tests, cloud recovery, and OAuth integration were not performed. These static checks do not prove a future implementation meets functional or quality requirements.

**Handoff state: Phase 1 complete; stopped for review. Phase 2 has not started.**
