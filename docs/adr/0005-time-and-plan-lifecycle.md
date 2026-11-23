# ADR 0005: Time representation and immutable screening details

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Movie visits are scheduled by theatre-local date and time, while devices may be elsewhere. Changing a screening after guests request to join can silently invalidate their intent.

## Decision

Persist one UTC start instant and reference a theatre with an immutable IANA timezone. Derive local date/time; never persist a device-local timestamp as the screening instant. Require the client to resolve daylight saving gaps/folds explicitly. Movie, theatre, and start instant are immutable after creation. Permit capacity/note edits and cancellation before start only.

Store active/cancelled plan state; derive upcoming/past at read time using database time. Freeze new transitions and discussion posts at start. Preserve authorized read history without a completion worker.

## Alternatives

Storing a timezone-free local timestamp is ambiguous. Fixed UTC offsets cannot describe future daylight saving rules. Editable screenings would require notification, reconfirmation, and versioned acceptance flows. A scheduled completion worker introduces lag without helping enforce the time boundary.

## Consequences

Hosts must cancel/recreate when rescheduling. Theatre zones and tzdata need careful catalog maintenance. Historical pending requests can remain pending but non-actionable. Any future event-completion feature requires a new lifecycle decision rather than changing the meaning of stored active status.
