# Security and privacy design

> Phase 2A reconciliation: the [decision register](../governance/decision-register.md) distinguishes approved product policy from unresolved security design. Identity/profile implementation is blocked against the conflicting historical contract/schema. Additional personal data, verification methods, or public exposure require their applicable human approvals; this document approves none.

## Data boundaries

The retained Phase 1 data design proposes minimal profile data, a Google subject link, sessions, public plan data, private meetup notes, requests, and discussion messages. Approved requirements now also call for private mandatory mobile verification and public name and age only; the phone/age data and assurance designs are pending review. It does not collect face images, embeddings, recognition results, liveness data, biometric identifiers, or onboarding biometrics. Profile images, Google photos, camera permissions, and biometric SDKs are outside scope.

The device, network, and every incoming ID or token are untrusted. The backend authenticates credentials and authorizes each resource operation; PostgreSQL is reachable only by private service identities. Publicly visible profile attributes are name and age only; cinema and meetup fields are separate product data. The retained private-coordination proposal limits guest-list identities, meetup notes, and messages to current members. Mobile numbers, Google subjects, verification details, and session data stay private. Display names should not be assumed to be legal identities.

## Threats and controls

| Threat | Proposed control | Verification needed later |
| --- | --- | --- |
| Forged/replayed Google credential | Verified signature/issuer/audience/expiry/authorized party and one-use expiring server nonce | Negative token cases; concurrent challenge exchange |
| Session theft or refresh replay | TLS, Keystore-backed storage, short access TTL, checked session status, refresh rotation/reuse revocation | Concurrent refresh and logout/revocation tests |
| IDOR / hidden guest enumeration | Actor-derived ownership, membership in every read/write use case, private-resource 404 | Authorization matrix and guessed UUID tests |
| Overfilled plan | Common row-lock order and authoritative approved count | Real PostgreSQL race tests |
| SQL injection / content injection | Bound ORM queries, strict schemas, bounded plain text, no HTML rendering | Malicious input and escaping checks |
| Credential/content leakage | No body logging, redacted traces, no secrets in crash reports or APK | Logging and artifact inspection |
| Spam or harassment | Proposed rate limits and no unsolicited direct messages; approved 18+ policy with assurance unresolved | Moderation/reporting/blocking and incident process must be decided before release |
| Stale private cache | No initial disk cache for notes/discussion; clear on auth/membership change, server reauthorization | Offline/resume and withdrawal race tests |
| Privileged operator abuse | Separate roles, least privilege, metadata audit, reviewed operational procedures | Access and audit review |

Disabling a user rejects their sessions and writes immediately. Automated moderation, face-based identity assurance, and biometric checks are not solutions proposed here.

## Identity and account lifecycle

Google ID tokens are transient inputs and are not persisted or logged. Default Day display name may be taken from a validated Google claim, sanitized and length-limited; if absent, use a neutral `Movie fan` until changed. Do not request contacts, calendar, photos, or broad Google API scopes. Day's stable identity is the internal UUID linked to verified Google issuer/subject, not the email address.

Minimum age 18 is an approved product decision (D-002), superseding the old adults-only assumption (S-001). Google account selection, temporary control of a mobile number through OTP, and self-reported age do not establish adulthood, real-world trust, or attendance. The assurance method and public-age source/update semantics remain blocked for review (D-020, D-021). Do not infer DOB, document collection, facial checks, or additional identity verification. Google and OTP are approved login methods, and phone verification is mandatory for every account; account linking, recovery, and access gating need a reviewed design (D-022). Account export, deletion, disabled-host plans, abuse appeals, and retention/legal holds are unresolved release requirements. No automated deletion process or account-management endpoint is implied by this specification.

## Retention and secrets

Follow the proposed durations in [database design](../data/database-design.md), subject to review. Encrypt transport, disks, backups, and protected device credentials. Signing keys and digest/cursor secrets reside in a managed secret store, are environment specific, and need rotation with overlapping verification windows. Refresh digests include a key version so older credentials can be verified until expiration or intentionally revoked.

Audit metadata records actor, action, resource, reason, time, and request ID; it must not contain notes, messages, or tokens. Product content should not be repurposed for analytics without a separate decision. Operational monitoring should aggregate by route and error code.

Incident procedures must cover session-family revocation, key compromise, credential rotation, access review, and communication obligations before a public launch. These are operational specifications, not implemented controls or a claim of legal compliance.
