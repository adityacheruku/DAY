# B03 — Authentication, Mandatory Verified Mobile Access, Linking, and Recovery Proposal

> **Status: Proposed; awaiting human decisions.** Prepared on 2026-11-26 within the India initial MVP launch scope (`AP-021`, `D-015` region scope only) and building on the unmerged B02 proposal ([b02-eligibility-public-age-proposal.md](b02-eligibility-public-age-proposal.md)). This document makes no policy approval, selects no OTP vendor, authorizes no spending, collection, or implementation, and makes no edits to frozen `docs/api/openapi.yaml` or `docs/data/database-design.md`. `D-022` remains **Blocked** and `D-023` remains **Deferred**; `D-020`/`D-021` remain **Blocked** external dependencies.

## 1. Executive summary and scope boundaries

### 1.1 Objective and constraints

Day supports both **Google sign-in** and **mobile OTP login**, and **every account—including Google users—must verify a mobile number** (`D-004`, `ID-03`, `S-002`). This proposal specifies the logical identity, authentication, session, account-linking, recovery, phone-change, recycled-number, and OTP-abuse/cost controls needed before `B04` (OpenAPI revision) and `B05` (PostgreSQL schema revision) can proceed.

### 1.2 Key architectural positions

1. **Eligibility is modeled strictly as an unresolved dependency:** Authentication (`PHONE_VERIFIED`) **never** grants MVP meetup access (`D-002`, `D-004`). Access to plan creation, discovery/joining, and public profiles remains gated by the unresolved B02 eligibility state (`D-020`/`D-021`), without selecting any age-verification method or bypassing the 18+ gate here.
2. **Primary identity & credential separation:** Day's stable account key is internal UUID `user_id`. Google `(issuer, subject)` and verified E.164 `phone_number` are separate, uniquely indexed authentication bindings—**never** email addresses (`ADR 0004`) and never displayed publicly (`D-003`).
3. **No automatic account merging (`D-022`):** Unauthenticated or OTP-only sign-in must **never** silently merge a Google account with an existing phone-verified account (or overwrite an existing Google binding), because silent merges risk account takeover via recycled numbers or temporary SIM compromise.
4. **Anti-recycling protection for dormant accounts:** In India, deactivated numbers undergo a minimum **90-day** non-allocation quarantine before carrier reassignment (TRAI), yet dormant app accounts can outlive 90 days. B03 proposes explicit step-up and clean-slate takeover protections so a new subscriber receiving a recycled number cannot inherit a prior user's private meetup history (`D-013`) or any prior phone-linked eligibility.
5. **India SMS OTP prerequisites (`D-023`):** Commercial A2P OTP delivery in India requires **TRAI TCCCPR DLT** registration (Principal Entity ID, Service Implicit 6-char Header, and exact `{#var#}` Content Template ID) before any live OTP provider can operate (`G-07`). Android must use **SMS Retriever API** or **SMS User Consent API**—never `READ_SMS`/`RECEIVE_SMS`.

---

## 2. Requirements and decision traceability

| Requirement / Gate | Source | Impact on B03 Design |
| --- | --- | --- |
| Google sign-in + mobile OTP login; mandatory verified mobile for every account | [decision-register.md](../../governance/decision-register.md) `D-004`, `S-002`; [requirements.md](../requirements.md) `ID-01`, `ID-03` | Every user must hold an active verified mobile number before leaving auth-restricted onboarding; Google-only access is rejected. |
| 18+ minimum age; Google & OTP do not prove adulthood | `D-002`, `D-004`, `ID-04`, `D-020`, `D-021` | B03 enforces `PHONE_VERIFIED` as a prerequisite, then hands off to B02's unresolved eligibility gate (`NOT_EVALUATED` / `ELIGIBLE`). |
| Public attributes are name + age only; phone, Google sub, sessions stay private | `D-003`, `PF-01`, `G-06`; [privacy-and-security.md](../../security/privacy-and-security.md) | Phone numbers, OTP challenges, Google subjects, and session IDs never appear in public endpoints, peer summaries, or logs. |
| No biometrics, face verification, photos, gender, or unapproved PII | `D-005`, `G-02`, `G-03` | Android Keystore refresh storage must not require biometric auth (`ADR 0004`); no email storage or `READ_SMS` permissions. |
| India initial launch region (`AP-021`); no vendor/spend without `G-07` | [approval-gates.md](../../governance/approval-gates.md) `AP-021`, `G-07`; `D-015`, `D-023` | Documents India `+91` / TRAI DLT / 90-day recycling realities; keeps OTP provider selection and spend gated. |
| Account linking, recovery, phone change, recycled numbers blocked | `D-022`, `D-023`, `G-05` | B03 proposes explicit policies for `D-022`/`D-023`; `D-022` stays Blocked until human decisions approve them. |
| Retention, deletion, disabled-host, moderation deferred | `D-018`, `D-019` | Proposed OTP/challenge/phone-history TTLs and disabled-account enforcement require `D-019` approval. |
| Session architecture baseline | [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [database-design.md](../../data/database-design.md), [android.md](../../architecture/android.md) | Preserves 15-min access JWT, 7-day rotating refresh credential, 30-day absolute session cap, refresh-reuse family revocation, and single-flight refresh. |

---

## 3. Identity model and authentication state machine

### 3.1 Conceptual identity bindings (no SQL/OpenAPI implementation)

- **`user_id` (UUID):** Immutable internal primary key.
- **Google identity binding (0 or 1 active per user):** Unique `(issuer, subject)` where `issuer` is canonicalized to `https://accounts.google.com` and `subject` is the verified OIDC `sub`. Google `email`, `picture`, and raw ID tokens are **not stored** (`ADR 0004`, `D-005`).
- **Verified mobile binding (0 during incomplete Google onboarding; 1 active for ready accounts):** E.164 `phone_e164` (`+91...` for India MVP, schema supports full E.164 `^\+[1-9][0-9]{4,14}$`), uniquely constrained across **active** accounts (`at most one active user_id per phone_e164`), plus `phone_verified_at` and `phone_last_reverified_at`.
- **External eligibility dependency (owned by B02):** B03 exposes `(user_id, auth_state, verified_phone_present, phone_changed_event)` to the authorization layer; B02's `eligibility_status` independently controls whether the user can access MVP meetup features.

### 3.2 Authentication & onboarding states (separate from B02 eligibility)

| State (design concept) | Credential state | Permitted endpoints / capabilities | Blocked capabilities | Exit transitions |
| --- | --- | --- | --- | --- |
| `UNAUTHENTICATED` | No active Day session | Initiate Google challenge or request/verify OTP | All profile, B02 eligibility, and meetup endpoints | `PHONE_VERIFICATION_REQUIRED` or `AUTH_READY` |
| `PHONE_VERIFICATION_REQUIRED` | Valid `google_sub` + restricted Day session; **no verified mobile yet** | Request/verify mobile OTP to bind phone; view own minimal auth status; logout; cancel/delete incomplete account (`D-019`) | **No** B02 eligibility checks, no public profile visibility, no plan discovery/create/join (`D-004` mandatory phone gate) | `AUTH_READY` (upon OTP verification) |
| `AUTH_READY` *(Eligibility still gated by B02)* | Active session + active `google_sub` (optional) and/or active `verified_phone` (mandatory) | Access B02 eligibility flow (`NOT_EVALUATED` -> ... -> `ELIGIBLE` when `D-020` exists); manage own auth/phone/Google link; logout | **All MVP meetup creation/joining/discussion remain blocked unless B02 `eligibility_status == ELIGIBLE`** | `PHONE_REVERIFY_REQUIRED`, `DISABLED`, or logged out |
| `PHONE_REVERIFY_REQUIRED` | Active `google_sub` session after reporting lost phone or detecting recycled/revoked phone | Bind & verify replacement mobile number via OTP; view read-only own auth status; logout | New meetup writes & phone-dependent actions paused until mobile re-verified; triggers B02 `RECHECK_NEEDED` if phone-linked | `AUTH_READY` |
| `DISABLED` | Account disabled (`users.status = disabled`) | None (all sessions & refresh attempts rejected immediately per `privacy-and-security.md`) | All endpoints | Support/admin resolution (`D-018`/`D-019`) |

---

## 4. Sign-in and verification flows

### 4.1 Google Sign-In + mandatory mobile verification

1. **Client challenge & Credential Manager:** Android obtains a one-use cryptographic `nonce` (`challenge_id` + `nonce_digest` in `auth_challenges`, 5-min TTL per `database-design.md`) and invokes Android Credential Manager (`GetGoogleIdOption.Builder().setServerClientId(WEB_CLIENT_ID).setNonce(...)`).
2. **Backend ID token verification:** Backend fetches Google's JWKS (`https://www.googleapis.com/oauth2/v3/certs`), validates signature, `aud == WEB_CLIENT_ID`, `iss in {"https://accounts.google.com", "accounts.google.com"}` (normalized to canonical `https://accounts.google.com`), `exp`, and single-use `nonce`, consuming the challenge atomically.
3. **Account lookup by `(issuer, subject)`:**
   - **Existing active user with verified mobile:** Issue Day access token (15m) + rotating refresh credential (7d, max 30d session), landing in `AUTH_READY` (still subject to B02 eligibility gate).
   - **Existing user with no verified mobile (abandoned earlier onboarding):** Issue restricted session in `PHONE_VERIFICATION_REQUIRED`.
   - **New `(issuer, subject)`:** Create `user` in `PHONE_VERIFICATION_REQUIRED` with restricted session; user must complete Section 4.2 OTP verification before leaving onboarding.

### 4.2 Mobile OTP login & phone binding

1. **Request OTP:** User submits E.164 mobile number (`+91...` in India MVP). Backend enforces rate/cost limits (Section 6), generates a cryptographically random 6-digit OTP, stores only its **keyed HMAC-SHA-256 digest** (`otp_challenges`: `challenge_id`, `phone_e164`, `purpose`, `code_digest`, `attempts=0`, `max_attempts=5`, `expires_at=now+5m`, `consumed_at=null`), and dispatches via the approved India DLT template. Response is **uniform** regardless of whether the phone number already exists (prevents account enumeration).
2. **Client autofill without `READ_SMS`:** Android uses **SMS Retriever API** (app-hash suffix in DLT-approved template) or **SMS User Consent API** (one-tap system prompt), requiring **zero** `READ_SMS` or `RECEIVE_SMS` permissions.
3. **Verify OTP (`single-use`, constant-time digest check):**
   - Invalid/expired/consumed/over-limit challenge returns generic `invalid_or_expired_otp` (`attempts` incremented atomically under challenge lock).
   - Valid OTP marks `consumed_at = now` atomically.
   - **Purpose A (`bind_phone` from `PHONE_VERIFICATION_REQUIRED` or `PHONE_REVERIFY_REQUIRED`):**
     - Checks whether `phone_e164` is already actively bound to a *different* `user_id`: if **yes**, **reject without auto-merging** (`409 phone_unavailable` or generic conflict notice; Section 5.1). If **no**, bind `phone_e164` to the current `user_id` and transition to `AUTH_READY` (issuing full auth-ready session tokens and revoking any prior pre-bind restricted session).
   - **Purpose B (`login` from `UNAUTHENTICATED`):**
     - If `phone_e164` is unbound -> create new `user` with verified `phone_e164` in `AUTH_READY` (B02 eligibility still `NOT_EVALUATED`).
     - If `phone_e164` is already bound -> apply **Recycled-Number & Hijack Checks (Section 5.3)** before issuing a session!

---

## 5. Account linking, phone changes, recovery, and recycled numbers (`D-022`)

### 5.1 Account linking policy (preventing silent hijacks)

| Scenario | Proposed Rule (`L1` — Explicit Authenticated Linking, No Auto-Merge) | Security Rationale |
| --- | --- | --- |
| User signs in with **new Google `(iss, sub)`**, then verifies an **existing phone** already bound to `user_A` | **Reject silent merge.** Do **not** attach the Google `(iss, sub)` to `user_A`, and do **not** transfer the phone off `user_A` without `user_A`'s re-authentication or recycled-number handling. | Prevents someone who temporarily controls a SIM (or received a recycled number) from attaching their Google account to `user_A`, or a Google user from hijacking `user_A`. |
| Authenticated `user_A` (signed in via OTP) wants to **add Google Sign-In** | Allowed **only** inside authenticated settings: user verifies a fresh Google Credential Manager challenge. Succeeds only if `(iss, sub)` is **not** bound to any other `user_id`; otherwise reject (`409`). | Explicit user intent under an authenticated session prevents accidental/hostile merges. |
| Authenticated `user_A` wants to **unlink Google** | Allowed **only** while `user_A` retains an active verified mobile number (`D-004`). Revokes sessions on other devices if requested. | Preserves mandatory mobile login (`D-004`). |

### 5.2 Phone number change (authenticated user)

1. **If user still has access to old phone OR Google account:** Require **fresh step-up authentication** (either fresh Google re-auth within 5 minutes OR verified OTP on `old_phone` for phone-only accounts) before permitting a change request.
2. **Verify new phone:** Run OTP challenge on `new_phone`. If `new_phone` is already actively bound to another `user_id`, reject (no silent stealing; subject to Section 5.3 if `user_B` is dormant/recycled).
3. **Atomic swap & downstream triggers:**
   - Replace active `phone_e164` with `new_phone`, update `phone_verified_at`, record `phone_change_audit` (preserving old phone hash briefly per `D-019` to block rapid abuse/cooldown bypasses without keeping raw PII forever).
   - Revoke other active refresh-token session families (`sessions.revoked_at = now`).
   - Emit `phone_changed` event to **B02**: per B02 Section 7.3, any phone-derived eligibility must transition `ELIGIBLE -> RECHECK_NEEDED` so a reassigned/changed number cannot carry over old MNO status.

### 5.3 Recycled phone numbers and dormant accounts

Under TRAI rules (`TRAI Handbook 2018`), mobile numbers deactivated for non-usage enter a mandatory **90-day** non-allocation quarantine before carrier recycling, yet a Day account could remain inactive for months or years beyond 90 days. Without safeguards, a new subscriber receiving a recycled `+91` number could log via SMS OTP into the previous subscriber's Day account and view their private meetup history (`D-013`) or inherit prior eligibility.

**Proposed Anti-Recycling Controls (requiring `D-022` / `G-05` approval):**

1. **Dormancy / New-Device Guard on OTP Login:** If an OTP `login` targets an existing `user_id` whose last authenticated activity exceeds a proposed dormancy window (e.g., **90 days**, aligned with TRAI's minimum quarantine period) OR from a new device when a `google_sub` is already linked:
   - **If `google_sub` is linked:** **Do not grant direct access via SMS OTP alone.** Require Google Sign-In step-up to prove continuity with the original account holder—or offer **"I'm a new owner of this phone number"** (explicit clean-slate path below).
   - **If phone-only (no `google_sub`) and dormant > 90 days:** Present a neutral prompt without exposing the prior owner's name, age, or plans (e.g., *"Continue existing account or start fresh?"* — actually **better security**: require secondary confirmation or treat > 90-day phone-only dormant logins under a defined `D-022` policy—either clean-slate archive of the old account if ownership cannot be confirmed, or explicit user confirmation with **zero prior history disclosed** until ownership is proven!).
2. **Clean-Slate New-Owner Reassignment (Recycled Number Resolution):** When a user holds a verified OTP for `phone_e164` and proves (via inability to pass linked-Google step-up or explicit recycled-number claim) that they are a new subscriber—or after operator disconnect/SIM-swap signals if later integrated (`D-023`/`G-07`)—Day **archives/deactivates** (`RECYCLED_UNLINKED`) the stale phone binding on the old `user_id`, **revokes all sessions** on the old account, **never** exposes the old account's name/age/plans/messages to the new subscriber, and creates a **brand-new `user_id`** (`AUTH_READY`, B02 `NOT_EVALUATED`) for the new subscriber!
   - *Trade-off to decide in `D-022`:* Allowing instant clean-slate unlinking of a dormant (>90d) phone-only account lets recycled-number owners onboard cleanly, whereas for an **active** (<90d) account with a linked `google_sub`, the prior owner keeps their account in `PHONE_REVERIFY_REQUIRED` until they bind a new number—preventing griefing/lockout of active users.

### 5.4 Account recovery flows

| Lost credential | Remaining credential | Proposed recovery route | Access & security consequences |
| --- | --- | --- | --- |
| **Lost Google account** | Active verified mobile number | Sign in via **Mobile OTP** (subject to Section 5.3 dormancy/step-up rules); optionally unlink old `google_sub` and link a new Google account after step-up OTP. | Revokes prior device sessions; preserves `user_id` & authorized B01 history; **no B02 eligibility bypass**. |
| **Lost / changed mobile SIM** | Active linked Google account | Sign in via **Google Credential Manager**. Because `phone_e164` is flagged unreachable/lost (user triggers "Lost my phone number" or fails re-verification), account enters **`PHONE_REVERIFY_REQUIRED`** -> user binds a new mobile number via OTP. | **Never bypasses `D-004`:** cannot host/join/use product while without a verified phone; revokes old sessions; triggers B02 `RECHECK_NEEDED` if phone-linked. |
| **Lost BOTH Google & mobile SIM** | Neither | **No insecure recovery backdoor** (email/security-question reset is disallowed because email is not stored and is easily social-engineered). User registers a new account or uses future audited support (`D-018`) strictly for account closure/deletion (`D-019`). | Protects private meetup history (`D-013`) from social-engineered takeover. |

---

## 6. India OTP delivery, enumeration, abuse, cost, and secret design (`D-023`)

> All vendor/budget/rate parameters below are **Proposed** defaults (`D-023` remains Deferred; no CPaaS vendor or spend is authorized without `G-07`).

### 6.1 India TCCCPR / DLT regulatory prerequisites

To deliver commercial SMS OTPs to Indian `+91` numbers under TRAI's **TCCCPR 2018** framework, Day must complete prior to live OTP launch:
1. Register as a **Principal Entity (PE)** on an Indian telecom DLT portal (e.g., Jio TrueConnect, VILPower, Airtel/Smartping) using company KYC (PAN/GST/incorporation).
2. Register a 6-character **Service Implicit** Header (Sender ID).
3. Register exact **OTP Content Templates** using `{#var#}` placeholders and an SMS Retriever app-hash suffix if using SMS Retriever.
4. Pass `dltEntityId`, `dltHeaderId`, and `dltTemplateId` through the chosen CPaaS/SMS gateway (`G-07`); mismatched text is scrubbed/blocked by operators.

### 6.2 OTP security, lifetime, and rate-limiting (NIST SP 800-63B alignment)

Under **NIST SP 800-63B Section 5.1**, PSTN/SMS out-of-band authentication is a **Restricted Authenticator** (vulnerable to SIM-swap, interception, and number porting):
- **Single-use & short TTL:** Proposed **5-minute** expiration (strictly `<= 10 minutes` per NIST SP 800-63B Section 5.1.3.2); consumed atomically on first valid verification (`consumed_at IS NOT NULL`).
- **Verification attempt cap:** Proposed **max 5 wrong guesses** per OTP challenge (plus progressive cooldown across failed challenges, well within NIST SP 800-63B's `<= 100` consecutive failed attempts cap).
- **Resend & SMS-pumping (AIT) cost controls (`G-07`):**
  - Resend cooldown: **60 seconds** between sends for the same phone; invalidates/replaces prior unconsumed challenge digest or enforces fixed window.
  - Per-phone cap: proposed **5 OTP dispatches / hour** and **10 / 24 hours** (configurable).
  - Pre-OTP abuse gates: **Google Play Integrity API** token verification on Android OTP requests + per-IP/subnet token bucket to block automated SMS toll-fraud/pumping bots before paid SMS dispatch (`G-07`).
  - Monthly/daily spend circuit-breaker alerts at the CPaaS/gateway (`G-07`).
- **Anti-enumeration:** `/auth/otp/request` and `/auth/otp/verify` return uniform status shapes and timing-safe comparisons; error messages never disclose whether a number is registered, Google-linked, or underage/ineligible.

### 6.3 Secrets and data-retention proposals (`D-019`)

- **OTP codes:** Never stored or logged in plaintext; store only `HMAC-SHA-256(pepper, challenge_id || otp_code)` with environment-managed rotating secret key (`privacy-and-security.md`).
- **Challenge retention (`otp_challenges`, `auth_challenges`):** Proposed purge **24 hours** after expiration/consumption (matching `database-design.md` `auth_challenges` cleanup pattern, pending `D-019` approval).
- **Phone numbers:** Stored in PostgreSQL (encrypted at rest + strict access controls) with a keyed lookup digest if needed for cooldown/abuse checks after deletion (`D-019`). Never logged in application logs, crash reports, analytics, or HTTP query strings.

---

## 7. Proposed data and operations inventory (no SQL/OpenAPI changes)

| Entity / Concept | Status | Purpose | Source | Readers | Proposed Retention (`D-019`) | Downstream Owner |
| --- | --- | --- | --- | --- | --- | --- |
| `users` (`id`, `display_name`, `status`) | Existing baseline | Stable user identity & disablement | Server / Auth | Internal auth; public `display_name` when `ELIGIBLE` | Account lifetime (`D-019`) | `B05` |
| `google_identities` (`user_id`, `issuer`, `subject`) | Existing baseline (`S-002` revised) | Link Google `(iss, sub)` without email | Verified Google ID token | Auth service only (**private**) | Until unlinked or deleted | `B05` |
| `user_phones` (`user_id`, `phone_e164`, `verified_at`, `status`) | **Proposed (`B03`)** | Mandatory verified mobile binding (`D-004`) | Verified OTP | Auth / B03 (+ B02 only if MNO rail ever approved) | Until replaced, recycled-unlinked, or deleted | `B04` / `B05` |
| `auth_challenges` (`id`, `nonce_digest`, `expires_at`, `consumed_at`) | Existing baseline | Google OIDC replay defense | Server CSPRNG | Auth service only | 24 hours (`D-019`) | `B05` |
| `otp_challenges` (`id`, `phone_e164`, `purpose`, `code_digest`, `attempts`, `expires_at`, `consumed_at`) | **Proposed (`B03`)** | Single-use OTP verification & rate-limiting | Server CSPRNG | Auth service only | 24 hours (`D-019`) | `B05` |
| `sessions` & `refresh_credentials` | Existing baseline (`ADR 0004`) | 15m JWT / 7d rotating refresh / 30d cap / reuse revocation | Auth service | Auth service only | Session expiry + 7d (`ADR 0004` / `D-019`) | `B05` |
| `phone_history_audit` (`user_id`, `phone_digest`, `event_type`, `occurred_at`) | **Proposed (`B03`)** | Cooldowns, recycled-number audit, support dispute trace | Auth service | Restricted security/audit | Bounded TTL (`D-019`) | `B05` |

---

## 8. Proposed future acceptance scenarios (not executed tests)

> Future acceptance criteria for `B04`/`B05`/implementation once `D-022`/`D-023` are resolved; **none of these have been executed here**.

| Scenario ID | Scenario | Expected outcome | Dependencies |
| --- | --- | --- | --- |
| `B03-ACC-01` | New user completes Google Sign-In (`sub_1`) without verifying a mobile number and calls plan discovery/create/B02 endpoints | Session stays in `PHONE_VERIFICATION_REQUIRED`; all product and B02 endpoints reject (`403` phone-verification required) | `D-022`, `B04` |
| `B03-ACC-02` | User completes Google Sign-In + SMS OTP (`AUTH_READY`), with B02 `eligibility_status = NOT_EVALUATED` | Auth succeeds, **but** meetup creation/join/public profile remain blocked by B02 eligibility guard | `D-020`, `D-021`, `D-022` |
| `B03-ACC-03` | User signs in with new `google_sub` and tries to verify a phone already bound to active `user_A` | Silent account merge rejected (`409`); `user_A`'s data, phone, and `google_sub` remain untouched | `D-022`, `B04` |
| `B03-ACC-04` | Expired (>5m), already-consumed, or 6th wrong OTP attempt on `otp_challenge_id` | Rejected uniformly; OTP digest cannot be replayed; rate-limit blocks brute-force | `D-023`, `B04` |
| `B03-ACC-05` | Authenticated user changes verified mobile number (`old_phone` -> `new_phone`) | Step-up auth required; other device sessions revoked; B02 notified (`RECHECK_NEEDED` if phone-linked eligibility used) | `D-022`, `D-020`, `B04` |
| `B03-ACC-06` | User loses phone SIM, logs in via linked Google account, and marks phone lost | Enters `PHONE_REVERIFY_REQUIRED`; old device sessions revoked; meetup writes paused until new mobile verified | `D-022`, `B04` |
| `B03-ACC-07` | New subscriber with recycled `+91` number attempts OTP login against dormant (>90d) `google_sub`-linked account | OTP alone does **not** expose prior user's profile or plans; requires Google step-up or clean-slate archive creating a fresh `user_id` (`NOT_EVALUATED`) | `D-022`, `D-019` |
| `B03-ACC-08` | Bot spams `/auth/otp/request` without valid Play Integrity or beyond per-phone/IP limits | Rate-limited before invoking paid SMS gateway; uniform non-enumerating responses | `D-023`, `G-07` |
| `B03-ACC-09` | Refresh credential reused after rotation (`ADR 0004` reuse check) | Entire session family revoked immediately (`revoked_at` set) | `D-022`, `ADR 0004` |

---

## 9. Explicit human decision table (`D-022`, `D-023`)

| Decision ID & Question | Recommended choice & alternatives | Data / privacy / access / cost consequences | Conflicting or changed requirement | Work unblocked by approval | Work that remains blocked |
| --- | --- | --- | --- | --- | --- |
| **`D-022-A` Account Linking Policy:** Confirm **no automatic merging** (`L1`: explicit authenticated linking only)? | **Recommended (`L1`):** Reject silent merges across Google and OTP; require authenticated settings flow to add/unlink Google.<br>**Alt:** Allow OTP takeover of unlinked Google accounts. | Prevents SIM-swap / recycled-number hijacks of Google-linked accounts; user who accidentally created two accounts must delete one or use support. | Preserves `D-004` and `D-022` no-auto-merge safeguard. | Unblocks `B04` `/auth/google`, `/auth/otp/*`, `/auth/link-google` contracts and `B05` unique indexes. | `B04`/`B05` identity contracts still wait for `D-020`/`D-021` for public profile & eligibility fields. |
| **`D-022-B` Recycled-Number & Dormancy Policy:** How should Day treat OTP logins on dormant (>90d) or reassigned numbers? | **Recommended:** Require Google step-up on `google_sub`-linked accounts on new device/dormancy; support clean-slate archive (`RECYCLED_UNLINKED`) creating a fresh `user_id` with **zero prior history exposed** (exact dormancy threshold e.g. 90d aligned with TRAI quarantine).<br>**Alt:** Always allow OTP login to dormant phone-only accounts (high privacy leak risk on recycled numbers). | Eliminates recycled-number exposure of prior meetup history (`D-013`) and resets phone-linked B02 eligibility; legitimate >90d phone-only users without Google may need to start a fresh account. | Requires `G-05` confirmation if dormant >90d phone-only accounts require re-onboarding. | Unblocks recovery & phone-reassignment state machine in `B04`/`B05`. | Live MNO SIM-swap/disconnect API checks (if ever added) remain gated by `G-07`. |
| **`D-022-C` Lost-SIM / Phone-Reverification Access:** While in `PHONE_REVERIFY_REQUIRED`, block all product writes until new phone verified? | **Recommended:** Yes—pause all meetup mutations and allow only phone re-verification, auth status, and logout (`D-004` strict compliance).<br>**Alt:** Temporary grace window without verified phone. | Strictly enforces mandatory verified mobile access (`D-004`). | Preserves `D-004`. | Unblocks `B04` error codes & Android auth-gating state machine. | Implementation remains gated until `B04`/`B05` & `G-11`. |
| **`D-023` India SMS OTP Provider, DLT, Budgets & Rate Limits (`G-07`):** Approve proposed 5m TTL, 5 max attempts, 60s resend cooldown, Play Integrity pre-gate, and authorize CPaaS/DLT quoting? | **Recommended:** Approve proposed OTP limits/security parameters and authorize zero-spend CPaaS/DLT vendor quoting for India (`+91`).<br>**Alt:** Defer OTP quoting until `D-020`/`D-021` are settled. | Protects against SMS toll-fraud/pumping (`G-07`); DLT registration requires business KYC (PAN/GST) before live SMS. | None (`D-023` is Deferred; live SMS spend requires `G-07`). | Unblocks `D-023` vendor comparison & `B04` OTP endpoint schemas. | Live CPaaS contract, DLT fees, and SMS sending remain blocked under `G-07`. |

---

## 10. Research sources and verification record

All external sources were checked on **2026-11-26** with zero vendor accounts, DLT registrations, or live OTP sends executed.

| Complete URL | Type / Date | Supporting passage / facts | Status & limitations |
| --- | --- | --- | --- |
| `https://developer.android.com/identity/sign-in/credential-manager-siwg-implementation` | Android official docs (accessed `2026-11-26`) | Credential Manager `GetGoogleIdOption`, `WEB_CLIENT_ID`, `setNonce()`, `GoogleIdTokenCredential` extraction | `HTTP 200` |
| `https://developers.google.com/identity/gsi/web/guides/verify-google-id-token` | Google Identity docs (accessed `2026-11-26`) | Server-side ID token verification (`aud`, `iss` = `accounts.google.com` or `https://accounts.google.com`, `exp`, `sub` as unique key instead of email) | `HTTP 200` |
| `https://developers.google.com/identity/sms-retriever/overview` and `https://developer.android.com/identity/sms-retriever` | Android/Google Identity docs (accessed `2026-11-26`) | SMS Retriever API (11-char app hash) and SMS User Consent API (one-tap prompt) avoid `READ_SMS`/`RECEIVE_SMS` permissions | `HTTP 200` |
| `https://pages.nist.gov/800-63-3/sp800-63b.html` | NIST SP 800-63B standard | Section `5.1` (PSTN/SMS OOB Restricted status, single-use, `<= 10 min` lifetime, `<= 100` consecutive failed attempts), Section `6.1` (phone reassignment = new binding), Section `7` (session management), Section `8.3` (recovery) | `HTTP 200` (US federal technical standard cited as security benchmark, not Indian law) |
| `https://www.trai.gov.in/sites/default/files/2024-09/TRAI_Handbook_2018_Eng.pdf` and `https://www.trai.gov.in/sites/default/files/2024-11/VAS%20KSS_02082024.pdf` | TRAI India official documents | 90-day non-usage deactivation protection and India telecom number lifecycle / consumer protection rules; 90-day post-deactivation reallocation quarantine context | `HTTP 200` (TRAI TCCCPR Consultation Paper URL `https://www.trai.gov.in/sites/default/files/Consultation_Paper_28082024.pdf` returned `HTTP 404`; DLT `dltEntityId`/`dltHeaderId`/`dltTemplateId` integration mechanics verified via `search_web` pending direct CPaaS/DLT portal onboarding under `G-07`) |
