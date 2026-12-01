# Frontend software architecture and integration brief

**Status:** feasibility input, not a binding build specification. Snapshot and decision precedence are in the [packet index](README.md). Owners must revalidate refs, product decisions, API contracts and environment access before work starts. Relative links point to the repository, which may require authorized access.

## 1. Product and context

DAY helps adults discover a movie meetup, express interest and receive an organizer decision. The target described here is the existing Android app. The backend is a Python/FastAPI modular application with PostgreSQL. Android is Kotlin/Compose; the server authenticates the actor and is the source of truth for private access and meetup state.

```mermaid
flowchart LR
  Person --> Android[Android: Compose UI and state]
  Android -->|HTTPS + Day session| API[FastAPI access boundary and meetup routes]
  API --> Service[Meetup application service]
  Service --> DB[(PostgreSQL)]
  API -. development only .-> Fixture[Fixture catalog and test identity]
  Android -. planned integration .-> Identity[Auth and backup-factor flow]
```

The diagram shows responsibilities, not proof of a deployed service. The current default launcher is fail-closed without production authentication; a separate debug path demonstrates the connected slice. Do not embed development bearer tokens or use fixture identity in release.

## 2. Availability and integration matrix

| Journey / capability | Evidence at snapshot | What a frontend team can do now | Dependencies / qualification |
| --- | --- | --- | --- |
| Discover, details, express interest, own request, withdrawal | Android connected slice and FastAPI routes on main; [contract](../../../docs/api/b01-connected-slice-openapi.yaml) | Assess the existing UI; implement and demonstrate against a synthetic local backend or explicit mocks | Catalog labels are fixtures. Release authentication and a shared test environment are not established. Preserve uncertainty guard. |
| Organizer request list, approve/decline, resize/cancel | Backend routes in connected-slice contract | Scope UI and state handling, using a local backend or mocks as agreed | A complete organizer frontend journey is not established by the current guest slice. Version header applies to resize/cancel. |
| Mobile verification, account onboarding, backup, recovery, sessions, deletion | [PR #22](https://github.com/adityacheruku/DAY/pull/22) is draft/unmerged | Estimate provisional screens and stub adapters; inspect the exact current PR contract only with owner access | Re-review corrections and contract before integration. Live SMS provider/activation is not approved; Google production verification implementation and configuration need confirmation. Earlier review findings were for `d038c6f` and do not establish status of the newer head. |
| Real movie/theatre catalog, search/filters, plan creation | Product intent, not supplied by the connected-slice API | Prototype with clearly labeled synthetic data | Product scope, catalog source/licensing, backend endpoints and integration contract need decisions. |
| Private meetup note and discussion | Product proposal | Wireframes or mock flow only | Backend implementation, authorization, moderation and product decisions need confirmation. Do not expose private content through public caches. |
| DOB correction processing, release operations and deployment | Draft auth supports a correction-request concept; operational processing remains deferred | Design pending/acknowledgment state only against agreed contract | Review workflow, hosting, monitoring, provider contracts, security and release acceptance are not established by the slice. |

The historical [general OpenAPI](../../../docs/api/openapi.yaml) and older architecture documents include proposals; they are not proof that their endpoints are implemented. Verify any future endpoint against the actual source and accepted contract. No exact launch scope or timeline is implied by the table.

## 3. Interaction contract and difficult states

The current API routes provide `GET /slice/v1/me/access`, list/detail and own-request reads, interest and withdrawal posts, plus organizer list/decision/resize/cancel operations. Consult the [actual schema](../../../docs/api/b01-connected-slice-openapi.yaml) for request/response types, status codes and `If-Plan-Version`; do not infer a stable production auth API from development fixtures.

- Design loading, empty, offline, expired/unauthorized, ineligible, inaccessible, full, closed, conflict and stale-version states. A `403`/`404` affecting private data must remove inaccessible content from the current view. Organizer/request details must never be exposed to ordinary viewers.
- Withdrawal requires explicit confirmation. If dispatch may have committed but the response is lost, retain a durable unresolved-operation guard and show “check latest status”; a later pending status alone does not prove the original withdrawal cannot commit. Avoid a second withdrawal until conclusive resolution. Preserve this across restart and account changes. Do not invent automatic retries for uncertain writes.
- Keep server results authoritative. Protect UI from out-of-order responses and account switches: old account results must not populate the new account's state. Clear private state on logout or loss of access, including in-flight work and cached navigation state.
- Show the theatre, local date, local time and IANA time zone together when those values are available. Handle UTC conversion and timezone ambiguity with the accepted backend contract; do not guess times or promise local catalog accuracy.
- Use accessible text, meaningful labels, focus handling, error messaging and keyboard/screen-reader navigation. Validate at 100% and 200% system text settings on agreed devices; observe actual TalkBack traversal, modal focus return and speech. Existing 200% DOB/recovery-code captures in PR #22 predate applied scaling and do not prove those layouts.

## 4. Proposed client architecture and security boundaries

Use the existing Kotlin/Compose app as the starting point, subject to the candidate's assessment. Keep screen state and events separate from transport DTOs; use lifecycle-aware state holders and repository interfaces so mocks can be replaced with the real service. Explain any dependency or framework changes and tradeoffs. Android's [UI-layer guidance](https://developer.android.com/topic/architecture/ui-layer) describes screen-level state and unidirectional data flow; it is guidance, not proof this repository already implements every recommendation.

Use protected storage appropriate to the final reviewed session design, HTTPS for release, no credentials or sensitive values in logs, URLs, analytics, screenshots or crash reports, and no private-data persistence by default. Review session expiry, revocation, logout and storage failures with backend owners. Apply the relevant [OWASP MASVS](https://mas.owasp.org/MASVS/03-Using_the_MASVS/) storage, authentication and network categories as a review checklist; do not claim certification or compliance without assessment. Use synthetic identities and fixtures during discovery.

For accessibility, use [Android's scalable-content guidance](https://developer.android.com/develop/ui/compose/accessibility/scalable-content) and [accessibility testing guidance](https://developer.android.com/guide/topics/ui/accessibility/testing). [WCAG 2.2](https://www.w3.org/TR/WCAG22/) provides useful reference criteria for text scaling and contrast; its use here is a design benchmark, not a claim of legal applicability or conformance. Measure the actual selected color pairs and devices.

## 5. Deliverables and acceptance discussion

Ask the team to return architecture and screen/state inventory, interactive design or annotated wireframes, component/design-system approach, integration map, estimates by phase, staffing assumptions, risk register, test plan, handover and ownership. Identify exactly which deliverables run against mocks, local backend, or a real service. Include code review, source ownership, accessibility/device coverage and handling of regression fixes in the proposed statement of work.

Acceptance for any later implementation must be agreed separately. At minimum demonstrate the agreed journeys and their error states, no access to another account's private data, durable uncertainty handling, keyboard/TalkBack and scaling on agreed devices, and repeatable build/test instructions. Label untested or simulated behavior and record exact source revision, environment and evidence. Existing review artifacts do not establish these outcomes for a new build.
