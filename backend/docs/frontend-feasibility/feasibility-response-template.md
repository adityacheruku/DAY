# Frontend feasibility study: response template

**Respondent / date:**
**Repository and design access actually reviewed:**
**Snapshot and caveats:** [packet index](README.md) and [architecture brief](architecture-and-integration.md). This is a request for a proposal; do not start implementation or activate services based on this document.

## A. Recommendation and assumptions

1. Is the current Kotlin/Compose Android app a sound base to extend? Identify what to retain, replace or investigate, with evidence and consequences. Propose an alternative only with migration cost and risk.
2. Who is needed: Android engineer, UI/UX designer, backend engineer, QA/accessibility specialist and technical lead? Which responsibilities can one person realistically cover? Provide relevant examples of Android, accessibility and API integration experience.
3. What decisions, access, assets, devices, environments and dependencies must DAY provide? State what was not inspected. Separate discovery, a working prototype and release-ready delivery.
4. Is web or iOS requested? Default estimate is Android only; quote any other platform separately, including design, API and maintenance impact.

## B. Scope and integration

For each proposed screen, list entry/exit, user actions, loading/empty/offline/denied/error states, accessibility behavior and source of data. Cover sign-in/onboarding, backup and recovery, discovery, detail, interest, organizer decisions, withdrawal, profile and session/account management as applicable. Mark each **existing**, **needs frontend**, **mock only**, **backend dependency**, **policy decision**, or **out of scope**; a row may have more than one label.

Provide an integration matrix:

| Feature and screen | Endpoint / contract revision | Available now or dependency | Mock/demo behavior | Backend owner and expected decision | Estimate and risk |
| --- | --- | --- | --- | --- | --- |
| Example: uncertain withdrawal | Connected-slice contract, pinned revision | Existing slice; release auth pending | Simulated dropped response with durable guard | Agree how conclusive resolution is exposed | Team to fill |

Explicitly explain account isolation, stale/in-flight responses, logout, local credential failures and behavior after a withdrawal response is lost. Explain what prevents repeated dispatch after process death and why a pending status does not resolve uncertainty. Identify any API contract change as a proposal for backend review, not an existing feature.

## C. Delivery and commercial proposal

Provide separate line items and ranges for:

| Phase | Outputs and measurable acceptance | Skills / staffing | Effort range and elapsed range | Dependencies and assumptions | Price, currency and exclusions |
| --- | --- | --- | --- | --- | --- |
| Discovery and feasibility | | | | | |
| Design / design system | | | | | |
| Android slice using existing interfaces | | | | | |
| Auth and remaining backend integration | | | | | |
| Accessibility, QA, release handover | | | | | |
| Optional post-release support | | | | | |

Explain how backend delays affect the critical path, which work can run in parallel, confidence level and change-control approach. State whether external licenses, SMS, hosting, devices, taxes and ongoing maintenance are included. Do not activate paid services as part of discovery. Suggest milestones and payment terms for negotiation; no terms are preapproved by this request.

## D. Quality, ownership and handover

- Propose unit, UI and integration checks, test devices/API levels, 100%/200% scaling, TalkBack traversal/focus/speech, offline and interrupted-transaction scenarios. Differentiate automated checks, manual observations and unverified cases.
- Give a risk register with likelihood, impact, mitigation, owner and decision date. Include incomplete backend/auth, fixture-to-production changes, security/privacy, data loss, third-party dependencies, accessibility, delivery and maintenance.
- State source/design asset ownership and repository access needs; deliver source, design files, component documentation, build and environment instructions, test evidence and known issues. Describe code review and handover to the DAY maintainer.
- Provide two or three relevant project examples, the proposed actual team, availability and references if available. Identify subcontractors and how continuity is handled. Avoid personal data or credentials in examples.

## E. Questions for DAY before a fixed commitment

- Which flows and platforms are mandatory for the first release, and which are only prototypes? Who accepts designs and code?
- Are approved design assets, copy, device matrix, language/localization and accessibility targets available? What is the design handoff format?
- When will a safe shared backend, test accounts, stable API contracts and owner support be available? What happens when they are delayed?
- What product decisions remain for catalog sourcing, plan creation, private coordination, deletion consequences and recovery? Which dependencies require a separate policy or provider approval?
- What support period, security review, app-store release work and ongoing ownership are expected?

Return assumptions as questions or explicit estimates, not as decisions on DAY's behalf.
