# DAY frontend feasibility packet

**Audience:** prospective Android/frontend engineers or delivery teams
**Purpose:** request a technical feasibility study and a scoped proposal, not authorize implementation, provider activation, spending, release, or a change in product policy.
**Snapshot:** 1 December 2026; accepted `main` at `39691b976f3a6fa899686e4fa19dc0533c33b031`. Draft [auth PR #22](https://github.com/adityacheruku/DAY/pull/22) was at `727120e51f478df5b1254cda2f1e02ce02b320c0` when checked; it is open and unmerged and may change. Recheck both before estimating or integrating.

## Start here

1. [Architecture and integration brief](architecture-and-integration.md): existing Android/backend, intended journeys, boundaries, states, and future dependencies.
2. [Feasibility response and estimation template](feasibility-response-template.md): questions and deliverables to request from the team.
3. [Current connected-slice API](../../../docs/api/b01-connected-slice-openapi.yaml), [backend README](../../README.md), [Android README](../../../android/README.md), and [meetup rules](../../../docs/product/decisions/b01-meetup-rules.md): primary repository evidence.

## Executive assessment

DAY is an India-first movie-meetup product. An **Android engineer experienced in Kotlin and Jetpack Compose** can assess and extend the existing app; a generic web frontend hire alone may not have the skills needed. Ask for a UI/UX designer's contribution separately unless the candidate can demonstrate both. A web or iOS app is an optional proposal requiring its own scope, platform decision, estimate and approval.

A narrow Android discovery-to-withdrawal slice exists in the repository and is connected in local development to a FastAPI/PostgreSQL meetup service. It uses development identity and fixture metadata; the default production authentication boundary fails closed. This is a foundation for a feasibility exercise, not evidence of a live or launch-ready product. The draft auth work is separate and under review. Catalog sourcing, production integrations, and additional journeys have dependencies described in the architecture brief.

**Suggested engagement:** commission a short, paid discovery and estimation phase first. Ask for a separately priced proposal for extending the existing Android app, a dependency schedule, and a list of items that can only use mock data until backend contracts and environments are ready. The candidate should supply the duration and price; no market rate or delivery date is implied here. Access to private source, design files, and test environments should be granted only as needed through the owner's normal process, using synthetic data and no production secrets.

## Product constraints to communicate

- Initial access: verified mobile and an 18+ declaration; declaration is not proof of adulthood. Linked Google **or** acknowledged recovery codes are required before meetup access; a new-device sign-in needs the backup factor.
- DOB is private, retained during the account lifetime for calculated display age, with correction and deletion; public profiles show name and calculated age only. No verification badge, silent account merge, automatic recycled-number reassignment, mandatory ID/selfie, or support bypass.
- Capacity is 1–10 guests excluding the organizer. Interest is not a reserved place; approval consumes one. A person has one lifetime request per meetup, including terminal states. Declined/withdrawn requests cannot reopen; approved withdrawal releases a place and never automatically promotes another request.
- Organizer-only decisions, capacity changes and cancellation. The server remains authoritative about access, capacity, version and lifecycle. Pending alone cannot settle an uncertain withdrawal.
- Minimalist light UI, Roboto and accessible scaling; no ticketing, payments or advanced matching in the approved MVP. Other product features and dates require separate confirmation.

The product decisions above reflect the human instructions supplied with the independent PR #22 review, which supersede conflicting historical identity text. Other older design and governance records remain useful context but are not evidence of new approval. Nothing in this packet selects an SMS vendor, commits production OTP/session values, adopts a commercial/legal policy, or promises a launch date.
