# ADR 0007: Private polling coordination and minimal data

> Phase 2A reconciliation (2026-11-23): status remains **Proposed** for private coordination and retention. Only conflicting no-phone, name-only-profile, and age-policy-as-undecided clauses are superseded by confirmed requirements; no broader exposure or collection is approved. See [D-002–D-004, D-020–D-022, S-001, S-003, S-004](../governance/decision-register.md).

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Approved companions need to coordinate a visit. Private contact details, precise live location, and broad messaging are unnecessary to satisfy that need and increase abuse exposure.

## Decision

Use one member-only plain-text discussion and a private meetup note per plan. Host and currently approved guests can read; only upcoming active plans accept posts. Withdrawn guests lose private access immediately. Poll using a per-plan monotonic message sequence while the discussion is visible; defer sockets, push delivery, attachments, direct messages, and persistent private-device caching.

Expose only minimal public profile summaries. The original no-phone clause is superseded: private mobile verification is now mandatory (D-004, S-003). Publicly visible profile attributes are name and age only (D-003, S-004), with age semantics unresolved (D-021). Do not collect email, face images, biometric data, live user location, DOB, or documents by inference. Retention durations remain proposals pending review.

## Alternatives

Contact exchange outsources coordination but exposes private contact information. WebSockets/push improve timeliness but add infrastructure, lifecycle, and delivery complexity. Public discussion exposes meetup details and enables unsolicited contact.

## Consequences

Updates may take around one polling interval to appear. Revocation stops subsequent reads but cannot erase information already seen or captured. Moderation, reporting/blocking, account deletion/export, the unresolved assurance method for the approved 18+ policy, and user safety procedures must be settled before public launch; they are not solved by Google sign-in.
