# Product scope

> Phase 2A reconciliation (2026-11-23): confirmed requirements supersede only the identified conflicts. Other Phase 1 proposals remain unapproved. See the [decision register](../governance/decision-register.md), especially D-002–D-006 and S-001–S-004.

## Intended experience

A signed-in person selects a movie and theatre, chooses a date and time, and states how many companions they want. Other signed-in people browse upcoming plans, send a request, and wait for the host's decision. Approved companions and the host coordinate in a plan discussion and read a meetup note.

The theatre, local calendar date, local clock time, and IANA timezone must be shown together in any future implementation. This specifies information requirements, not a UI design.

## Proposed first implementation scope, subject to review

- A minimal public profile with name and age only; the source and update semantics of age remain blocked for review (D-003, D-021). No profile photograph.
- Google sign-in and mobile OTP login, with mandatory private mobile verification for every account, including Google users (D-004).
- Curated searchable movie and theatre catalogs. External provider selection and licensing remain open.
- Plan discovery with movie, theatre, theatre-local date, and available-space filters.
- Create and view plans; host may change capacity and the private meetup note or cancel a future plan.
- One request per guest per plan; host approves or declines; guest may withdraw.
- Host and approved companions have a plain-text discussion, retrieved through polling.
- A personal list of hosted and approved plans and a personal request list.

## Explicit boundaries

- Companion capacity is the number of **guests**, excluding the host. Initial proposed limit: 1–10 companions.
- A request asks for one person. Multi-person/group requests are excluded.
- Requests are not reservations. Only approval consumes a companion place.
- Movie, theatre, and start instant are immutable after creation. A host cancels and creates a new plan if those change.
- A plan may be cancelled only before its start. It becomes read-only at its start; history remains readable according to membership rules.
- Each guest gets one request lifecycle per plan. Withdrawn or declined requests cannot be resubmitted in the proposed first release.
- Movie runtimes and theatre listings are informational. No ticketing, seat allocation, showtime inventory, or guarantee of admission.
- Discussion is a single plan thread, without direct messages, media, receipts, editing, or deletion endpoints. Live sockets and push notifications are deferred.
- GPS, location tracking, contacts access, payment data, ratings, recommendation ML, and face/biometric processing are excluded.

## Assumptions needing product review

The minimum age of 18 is approved (D-002), replacing the former adults-only assumption (S-001). The assurance method remains blocked (D-020): self-reported age, Google sign-in, and phone OTP do not establish adulthood. Do not infer DOB collection, identity documents, or additional verification. Single-host plans, curated catalogs, a single launch region, and no invitation links or anonymous browsing remain proposals. No jurisdiction, moderation process, catalog license, or cloud provider has been selected.

Public plan information retains the proposed movie, theatre, time, capacity, and available-space fields. The only approved publicly visible profile attributes are name and age; exact age semantics remain unresolved. Technical resource IDs are not additional displayed profile attributes. Mobile numbers, Google subjects, verification details, and sessions stay private. Meetup notes, guest identities, and discussion are private to the host and currently approved companions. A guest loses private access immediately on withdrawal. Cancelled plans retain private history access for the host and companions whose requests remain approved.

## Phase boundary

Phase 1 produced reviewable specifications. Phase 2A is authorized for documentation/governance only; Phase 2B is not authorized. The approved MVP excludes ticket booking, payments, and advanced matching and calls for a simple, minimal UI. Remaining Phase 1 feature and domain proposals require their applicable decisions before implementation.
