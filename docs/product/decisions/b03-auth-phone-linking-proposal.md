# B03 — Authentication, Mandatory Verified Mobile Access, Linking, and Recovery Proposal

> **Status: Proposed; awaiting human decisions (`D-022`, `D-023`) and independent Codex Cloud re-review.** Revised on 2026-11-26 within the approved India initial MVP launch scope (`AP-021`, `D-015` region scope only) and stacked on unmerged PR #14 (`45e65ed034870411047e123ef1a9cddc8db894ae`, [b02-eligibility-public-age-proposal.md](b02-eligibility-public-age-proposal.md)). This document approves no policy, selects no OTP vendor, authorizes no spending, data collection, or implementation, and makes no edits to frozen [openapi.yaml](../../api/openapi.yaml), [database-design.md](../../data/database-design.md), or B02 documents. `D-020`, `D-021`, and `D-022` remain **Blocked**; `D-023` remains **Deferred**.

## 1. Executive summary and scope boundaries

### 1.1 Objective and constraints

Day supports both **Google sign-in** and **mobile OTP login**, and **every account—including Google users—must hold an active verified mobile number** before entering product features (`D-004`, `ID-03`, `S-002`). This proposal defines the conceptual identity model, authentication state machine, linking/unlinking rules, phone-change controls, recovery boundaries, recycled-number handling boundaries, OTP abuse/cost/secret controls, and India regulatory prerequisites required before `B04` (OpenAPI revision) and `B05` (PostgreSQL schema revision).

### 1.2 Key architectural positions

1. **B02 eligibility remains an unresolved external dependency:** Satisfying mobile verification (`AUTH_READY`) **never** proves adulthood (`D-002`, `D-004`) and grants zero meetup access. Public profile visibility (`name` and `age` only per `D-003`), plan creation, discovery, joining, and messaging remain gated by B02's unresolved eligibility dependency (`D-020`/`D-021`).
2. **Primary identity & credential separation:** Day's immutable key is internal UUID `user_id`. Google `(issuer, subject)` and verified E.164 `phone_number` are separate, uniquely indexed authentication bindings—**never** email addresses ([ADR 0004](../../adr/0004-google-identity-and-day-sessions.md)) and never exposed in public endpoints (`D-003`).
3. **No automatic account merging (`D-022`):** Unauthenticated login or OTP verification must **never** silently merge a Google identity onto an existing phone-bound account, nor silently strip a phone binding from an existing account (`L1` policy).
4. **Heuristic number reassignment is explicitly unresolved (`B03-R1`):** Neither Day app inactivity, signing in from a new device, failing a Google step-up prompt, nor a claimant asserting *"this is a recycled number"* proves carrier number reassignment. Both active and dormant accounts must not lose bindings or sessions via heuristics, and a new number holder must never inherit a prior user's history (`D-013`). Automated reassignment remains **unresolved** without verified operator disconnect/reassignment evidence and explicit `D-022` approval.
5. **India SMS prerequisites & evaluated pre-gates (`D-023`):** Commercial A2P SMS OTP delivery to `+91` numbers requires **TRAI TCCCPR DLT** compliance (Principal Entity, approved header with `-S`/`-T` suffix confirmed per TSP classification, and approved template) under `G-07`. Android uses **SMS Retriever API** or **SMS User Consent API**—never `READ_SMS`/`RECEIVE_SMS`. **Google Play Integrity API** is documented as an **evaluated optional pre-gate**, not a settled prerequisite.

---

## 2. Requirements and decision traceability

| Requirement / Gate | Source | Impact on B03 Design |
| --- | --- | --- |
| Google sign-in + mobile OTP login; mandatory verified mobile | [decision-register.md](../../governance/decision-register.md) `D-004`, `S-002`; [requirements.md](../requirements.md) `ID-01`, `ID-03` | Every user must hold an active verified mobile number before leaving auth-restricted states; Google-only meetup access is rejected. |
| 18+ minimum age; Google & OTP do not prove adulthood | `D-002`, `D-004`, `ID-04`, `D-020`, `D-021` | `AUTH_READY` only supplies authenticated `user_id` + verified-phone signal; all product features still wait for external B02 `ELIGIBLE`. |
| Public attributes are name + age only; auth metadata stays private | `D-003`, `PF-01`, `G-06`; [privacy-and-security.md](../../security/privacy-and-security.md) | Phone numbers, OTP challenges, Google subjects, device verdicts, and sessions never appear publicly or in logs. |
| No biometrics, face verification, photos, or unapproved PII | `D-005`, `G-02`, `G-03` | Android Keystore refresh storage must not require biometric unlock ([ADR 0004](../../adr/0004-google-identity-and-day-sessions.md)); zero email storage or `READ_SMS` permission. |
| India initial launch region (`AP-021`); no vendor/spend without `G-07` | [approval-gates.md](../../governance/approval-gates.md) `AP-021`, `G-07`; `D-015`, `D-023` | Documents India `+91`, TCCCPR 2018/2025/2026 DLT rules, and TCPR number lifecycle; keeps vendor/spend gated. |
| Account linking, recovery, phone change, recycled numbers blocked | `D-022`, `D-023`, `G-05` | Proposals only; `D-022` stays Blocked and `D-023` Deferred awaiting human decisions. |
| Retention, deletion, disabled-account enforcement deferred | `D-018`, `D-019` | Challenge/audit TTLs and disabled-account cleanup require `D-019` approval before implementation. |
| Session architecture baseline | [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [database-design.md](../../data/database-design.md), [android.md](../../architecture/android.md) | Preserves 15-min access JWT, 7-day rotating refresh credential, 30-day session cap, refresh-reuse family revocation, and single-flight refresh. |

---

## 3. Identity model, state machine, and authoritative capability matrix

### 3.1 Conceptual identity bindings (no SQL/OpenAPI implementation)

- **`user_id` (UUID):** Immutable primary internal key.
- **Google binding (`0..1` active per `user_id`):** Unique active `(issuer, subject)` where `issuer` normalizes to `https://accounts.google.com` and `subject` is the verified OIDC `sub`. Email, avatar URL, and raw ID tokens are not persisted ([ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), `D-005`).
- **Verified mobile binding (`0` during incomplete onboarding or lost-phone reverification; `1` active for `AUTH_READY`):** E.164 `phone_e164` (`+91...` in India MVP; pattern `^\+[1-9][0-9]{4,14}$`), uniquely constrained so **at most one active user holds a given `phone_e164`**, alongside `phone_verified_at`.
- **Unresolved B02 eligibility boundary:** B03 emits `(user_id, auth_state, verified_phone_present, phone_changed_event)` to the authorization layer; B02 independently owns `eligibility_status` (`NOT_EVALUATED`, `PENDING`, `RECHECK_NEEDED`, `ELIGIBLE`, `INELIGIBLE`).

### 3.2 Authoritative authentication state & capability matrix (`B03-R6`)

Every endpoint and domain capability must obey this single consolidated matrix. Authentication states never override B02 eligibility or `D-013` privacy boundaries.

| Capability / Operation | `UNAUTHENTICATED` | `PHONE_VERIFICATION_REQUIRED` | `PHONE_REVERIFY_REQUIRED` | `AUTH_READY` + B02 `NOT ELIGIBLE` | `AUTH_READY` + B02 `ELIGIBLE` | `DISABLED` |
| --- | --- | --- | --- | --- | --- | --- |
| Google sign-in / Mobile OTP login start | Allowed | N/A | N/A | N/A | N/A | Rejected |
| Bind first phone via OTP | Rejected | Allowed (`bind_phone`) | N/A | N/A | N/A | Rejected |
| Bind replacement phone via OTP (`change_phone`) | Rejected | N/A | Allowed (requires fresh Google re-auth + conflict check) | Allowed (requires step-up proof of current phone or Google) | Allowed (requires step-up proof of current phone or Google) | Rejected |
| Link / unlink `google_sub` | Rejected | Rejected | Unlink disallowed while phone absent; Link rejected | Allowed with fresh step-up (`unlink` requires active phone) | Allowed with fresh step-up (`unlink` requires active phone) | Rejected |
| Mark current phone lost -> `PHONE_REVERIFY_REQUIRED` | Rejected | Rejected | Already in state | Allowed **only** with linked `google_sub` + fresh Google re-auth; revokes all other sessions | Allowed **only** with linked `google_sub` + fresh Google re-auth; revokes all other sessions | Rejected |
| Read own minimal auth status / Logout / Revoke other sessions | Rejected | Status + Logout allowed (revoke-others requires step-up) | Status + Logout allowed (revoke-others requires fresh Google) | Status + Logout allowed (revoke-others requires fresh step-up) | Status + Logout allowed (revoke-others requires fresh step-up) | Rejected |
| Cancel/delete incomplete account (`D-019` gated) | Rejected | Proposed (`D-019`) | Rejected (must resolve or follow `D-019`) | Proposed (`D-019`) | Proposed (`D-019`) | Rejected |
| Enter / advance B02 eligibility check (`D-020`/`D-021`) | Rejected | **Blocked** (`D-004`) | **Blocked** (`D-004`; prior phone-linked eligibility -> `RECHECK_NEEDED`) | Allowed (subject to B02 policy) | Allowed (recheck if needed) | Rejected |
| Public profile visibility (`name + age` only per `D-003`) | Hidden | Hidden | **Paused / Hidden** (`D-004`) | Hidden (`NOT_EVALUATED` / `INELIGIBLE`) | Visible to eligible peers (`D-003`) | Hidden |
| Plan discovery / browse | Rejected | **Blocked** | **Blocked** (`D-004` pause) | **Blocked** (B02 gate) | Allowed | Rejected |
| Plan writes (Create plan, Adjust capacity, Cancel plan) | Rejected | **Blocked** | **Blocked** (`D-004` pause) | **Blocked** (B02 gate) | Allowed (organizer checks per B01) | Rejected |
| Participation writes (Request join, Approve/Reject, Withdraw) | Rejected | **Blocked** | **Blocked** (`D-004` pause) | **Blocked** (B02 gate) | Allowed (capacity/lifetime checks per B01) | Rejected |
| Read own hosted / historical `D-013` meetup state | Rejected | **Blocked** | **Paused / Blocked** until verified phone restored *(open `D-022` item if read-only cancellation alert needed)* | **Blocked** unless B02 policy permits post-`RECHECK_NEEDED` own history *(B02/B04 scope)* | Allowed (private to participant/host per `D-013`) | Rejected |

**Compromised-session safeguard (`B03-R6`):** Possession of an existing access JWT or refresh credential alone **cannot** execute any credential mutation (`link_google`, `unlink_google`, `change_phone`, `mark_phone_lost`) or revoke other sessions. All sensitive account/security actions require **fresh step-up authentication** (Section 5.2), trigger an out-of-transaction security notice/audit entry (`NIST SP 800-63B-4 Sec. 4.1.2.1` and `Sec. 4.6`), and remain protected by refresh-token rotation + reuse family revocation ([ADR 0004](../../adr/0004-google-identity-and-day-sessions.md)). Note that any existing active meetup hosting while entering `PHONE_REVERIFY_REQUIRED` requires explicit `D-018`/`D-019` operational rules in `B04` so an unresolved lost-SIM host does not leave participants stranded.

---

## 4. Sign-in flows and pre-/post-OTP disclosure rules

### 4.1 Google Sign-In + mandatory mobile verification

1. **Challenge issuance & Credential Manager:** Android requests a single-use server `nonce` (`auth_challenges`: `challenge_id`, `purpose`, `expected_user_id_nullable`, `expected_session_id_nullable`, `nonce_digest`, `expires_at = now + 5m`) and invokes `GetGoogleIdOption.Builder().setServerClientId(WEB_CLIENT_ID).setNonce(...)`.
2. **Backend verification:** Backend validates RS256 signature against Google's JWKS (`https://www.googleapis.com/oauth2/v3/certs`), `aud == WEB_CLIENT_ID`, `iss` in `{"https://accounts.google.com", "accounts.google.com"}` (canonicalized to `https://accounts.google.com`), `exp > now`, `iat` within an acceptable freshness window (proposed `<= 5m` for step-up), and single-use `nonce` bound to `(challenge_id, purpose, expected_user_id, expected_session_id)`, atomically marking the challenge consumed.
3. **Branch by existing `(issuer, subject)`:**
   - Bound to existing `AUTH_READY` user (active verified phone present): issue `AUTH_READY` session tokens.
   - Bound to existing user with no active phone (`PHONE_VERIFICATION_REQUIRED` or `PHONE_REVERIFY_REQUIRED`): issue restricted session matching that state.
   - Unbound `(issuer, subject)`: create `user` in `PHONE_VERIFICATION_REQUIRED` and require Section 4.2 OTP verification (`bind_phone`) before leaving onboarding.

### 4.2 Account-existence and phone-linkage disclosure rules (`B03-R8`)

Because Day supports both mobile OTP and Google linking on unique phone numbers, unverified callers and post-OTP callers must be governed by explicit, non-contradictory disclosure rules:

| Stage & Caller Proof | Endpoints / Operations | Allowed Disclosure Rule | Forbidden Disclosure |
| --- | --- | --- | --- |
| **Stage 1: Pre-OTP Control** (caller has NOT submitted a valid OTP for `phone_e164`) | `POST /auth/otp/request`, failed `POST /auth/otp/verify` | **Strictly uniform, timing-safe response.** Return generic challenge acknowledgement (without confirming registration, Google linkage, cooldown lock, or B02 status); failed verify always returns `invalid_or_expired_otp`. | Never reveal whether `phone_e164` exists, has a `google_sub`, is disabled, or has eligibility history. |
| **Stage 2: Post-OTP Control — Authenticated Bind / Change** (`PHONE_VERIFICATION_REQUIRED`, `PHONE_REVERIFY_REQUIRED`, `change_phone`) | `POST /auth/otp/verify` (`bind_phone` / `change_phone`) after valid OTP proves current SIM possession | If `phone_e164` is already bound to a different `user_id`, **reject without merging** (`409 phone_unavailable` with neutral guidance that the number cannot be linked to a second account). Caller learns *at most* that the phone they currently hold is already bound elsewhere. | Never expose the existing owner's `user_id`, `display_name`, `age`, `google_sub` existence, or meetup history (`D-013`). |
| **Stage 2: Post-OTP Control — Unauthenticated `login` on Bound Number** | `POST /auth/otp/verify` (`login`) after valid OTP proves current SIM possession | **Option A (Zero-Linkage Disclosure, stricter privacy):** If `google_sub` is bound and step-up/protection applies, return a generic `"Unable to sign in with SMS alone; sign in with your linked method or review account notice"` without distinguishing whether a conflict vs Google-link exists.<br>**Option B (Guided Recovery, explicit `D-022` choice):** Prompt `"Sign in with Google to continue"` after valid OTP, acknowledging to the **current SIM holder only** that a Google credential protects this number. *(Requires `D-022` decision; never leaks name, age, Google ID/email, or history.)* | Never expose prior owner's profile, Google identifier, or plans (`D-013`); never silently merge or strip prior owner's account. |

---

## 5. Linking, authentication freshness, recovery, and recycled numbers (`D-022`)

### 5.1 Explicit account linking (`L1`, no auto-merge)

| Scenario | Proposed Rule (`L1`) | Binding & Atomicity Rule |
| --- | --- | --- |
| New Google `(iss, sub)` verifies OTP on `phone_e164` already bound to `user_A` | **Reject merge (`409 phone_unavailable`).** Neither Google binding nor phone binding moves. User must either sign in to `user_A` via its existing credential or delete the newly created empty incomplete `user_B`. | Unique active constraints on `(issuer, subject)` and `phone_e164` prevent duplicate binding. |
| Authenticated `user_A` links Google `(iss, sub)` in settings | Requires **fresh step-up authentication** on `user_A`'s existing active credential (fresh OTP on bound `phone_e164`) **and** fresh Google ID token bound to `(user_id=user_A, session_id, purpose=link_google, nonce)`. Succeeds only if `(iss, sub)` is unbound. | Executed as a single transactional compare-and-set expecting `google_identities` vacant for `user_A` and `(iss, sub)` unused; conflicts fail cleanly (`409`). |
| Authenticated `user_A` unlinks Google | Requires **fresh step-up authentication** (fresh OTP on bound `phone_e164` OR fresh Google re-auth matching `user_A`) **and** `user_A` must currently hold an active verified mobile number (`D-004`). | Atomic check confirms active `phone_e164` exists before deletion; revokes sessions on other devices and logs audit event. |

### 5.2 Authentication freshness, challenge binding, and concurrent mutation rules (`B03-R3`)

1. **What establishes "fresh" Google reauthentication (verified OIDC reality):**
   - Google's OIDC discovery metadata (`https://accounts.google.com/.well-known/openid-configuration`, retrieved `2026-11-26`) advertises `claims_supported`: `aud, email, email_verified, exp, family_name, given_name, iat, iss, name, picture, sub`. **`auth_time` is not in Google's standard `claims_supported`.**
   - Furthermore, Android Credential Manager (`GetGoogleIdOption`) mints a fresh ID token containing Day's single-use `nonce` and a fresh `iat` from the user's currently unlocked Android Google account **without necessarily prompting for a password or 2FA challenge** at Google.
   - Therefore, a fresh Google ID token (`iat` within `<= 5m`, single-use `nonce` bound to `(user_id, session_id, purpose, operation_id)`) proves **current interactive Android device/OS Google-session possession plus fresh Day challenge authorization**, **not** independent cryptographic 2FA at Google. If stronger proof of possession than Credential Manager silent/one-tap reuse is required in `B04`, Day must either require an explicit interactive user gesture or (where a verified mobile exists on `AUTH_READY`) require fresh OTP confirmation on the existing phone rather than treating silent Credential Manager re-tokens as strong multi-factor step-up.
2. **Binding every challenge to exact actor & operation:** Every `auth_challenge` (Google) and `otp_challenge` (SMS) used post-login must record and verify `(expected_user_id, expected_session_id, purpose, operation_id)`. A challenge minted for `login` or `bind_phone` is rejected if submitted to `change_phone`, `link_google`, `unlink_google`, `mark_phone_lost`, or `revoke_other_sessions` (`NIST SP 800-63B-4 Sec. 4.1.2.1`).
3. **Concurrent change & atomic state-transition design requirements (logical spec for `B04`/`B05`; not concurrency verification):**
   - All binding mutations (`change_phone`, `link_google`, `unlink_google`, `mark_phone_lost`) must serialize per `user_id` and target identifier using transactional row locks / compare-and-set preconditions (`WHERE user_id = :u AND expected_phone = :old AND expected_version = :v`) backed by partial unique indexes on active bindings.
   - Committing any binding change atomically: (a) invalidates all other pending `otp_challenges` and `auth_challenges` for that `user_id`, (b) revokes other active refresh-token session families (`sessions.revoked_at = now`), (c) emits `phone_changed` to B02 when the mobile number changes or drops, and (d) writes an immutable audit event (`NIST SP 800-63B-4 Sec. 4.1`, `Sec. 4.6`). Conflicting concurrent mutations fail deterministically with `409`.

### 5.3 Phone number change (authenticated `AUTH_READY` user)

1. **Step-up on existing binding:** Require fresh OTP verification on `old_phone` (phone-only account, or highest protection) **or** fresh Google step-up (with Section 5.2 Credential Manager caveat) within a `5-minute` step-up grant bound to `(user_id, session_id, operation=change_phone)`.
2. **Verify `new_phone`:** Issue `otp_challenge` bound to `(user_id, session_id, purpose=change_phone_new, phone_e164=new_phone)`. Upon valid single-use verification, check active uniqueness: if `new_phone` is already bound to another `user_id`, reject (`409 phone_unavailable`; never steal or auto-merge).
3. **Commit swap:** Atomically replace active `phone_e164`, update `phone_verified_at`, invalidate pending challenges, revoke other device sessions, notify user on available channel/audit log (`NIST Sec. 4.1.2.1` / `Sec. 4.6`), and emit `phone_changed` so B02 transitions prior phone-linked eligibility to `RECHECK_NEEDED`.

### 5.4 Consolidated recovery & conflict matrix (`B03-R2`)

| Case | Remaining Credential / Condition | Proposed Flow & Required Proof | Access, Sessions & Unresolved Trade-offs |
| --- | --- | --- | --- |
| **1. Google lost; mobile phone available** | Active verified `phone_e164` | User signs in via **Mobile OTP alone** (no Google step-up required when recovering from lost Google). To unlink lost `google_sub` or bind a new one in settings, user completes a fresh OTP confirmation on `phone_e164` (`purpose=unlink_google` / `link_google`). | Preserves `user_id`, active phone, and B01 history; revokes all other sessions on Google unlink/rebind; **no B02 eligibility bypass**. Note trade-off (`D-022`): SMS-only login on a `google_sub`-linked account makes Case 1 recoverable, whereas requiring Google step-up on new devices protects against SIM swap at the cost of locking out users who genuinely lost Google. **Must decide policy explicitly in `D-022`.** |
| **2. Phone lost / changed; Google available** | Active `google_sub` | User signs in via **Google Credential Manager**, selects *"Lost / changed phone number"* (step-up Google token bound to `mark_phone_lost`), moving account to **`PHONE_REVERIFY_REQUIRED`**. User then verifies an **unbound** replacement `phone_e164` via OTP (`purpose=bind_replacement_phone`) to return to `AUTH_READY`. | Entering `PHONE_REVERIFY_REQUIRED` revokes all existing sessions, pauses all product writes/visibility (`D-004`), and sends `phone_changed` -> B02 `RECHECK_NEEDED`. Replacement fails (`409`) if `new_phone` is already bound. No B02 or `D-004` bypass. *(Policy check for `D-022`: decide whether replacement takes effect immediately or after a cooling notice.)* |
| **3. Both Google and mobile phone lost** | Neither credential available | **Unrecoverable under non-proofed MVP identity (`D-005`, NIST Sec. `4.2.2`).** No email fallback (`D-005`, NIST Sec. `3.1.3.3`) and **no unauthenticated human-support bypass** (Day has no identity proofing or documents to verify ownership). User must register a fresh account with a new verified phone. | Protects `D-013` private meetup history from social engineering. Optional saved one-time recovery codes (`NIST Sec. 4.2.1.1`) can be evaluated later only under `D-022` + `D-019`. |
| **4. Phone-only account (`google_sub = NULL`)** | Active `phone_e164` (sign-in / phone change) OR lost `phone_e164` (unrecoverable) | Sign-in via Mobile OTP; phone change requires fresh OTP on `old_phone` + OTP on `new_phone`. If SIM is permanently lost while `google_sub = NULL`, treated as **Case 3 (unrecoverable)** because no secondary credential exists. | **Honest limitation:** Because no secondary credential exists, SMS OTP alone **cannot** distinguish a returning phone-only owner from a legitimate new subscriber who later receives the same carrier-recycled number. Users should be encouraged to link Google (`NIST Sec. 4.1.2.1`: maintain two authenticators) with clear notice (`Sec. 3.2.9`). |
| **5. New device sign-in** | User holds valid `google_sub` and/or `phone_e164` | Does **not** revoke bindings or archive the account. Google Sign-In works directly; SMS OTP login obeys whichever `D-022` policy is chosen in Case 1 regarding `google_sub`-linked accounts. Normal refresh/session limits apply ([ADR 0004](../../adr/0004-google-identity-and-day-sessions.md)). | Zero heuristic penalties purely for changing handsets. |
| **6. Shared, changed, or suspected recycled number** | `phone_e164` already bound to another `user_id` or user claims reassignment | **Never silently transfers bindings, revokes an active/dormant holder's sessions, or exposes prior owner data.** Conflicts fail safely (`409` or generic denial per Section 4.2). Automated reassignment remains **unresolved** (Section 5.5). | Prevents both recycled-number history leaks and attacker-triggered denial-of-service against legitimate owners. |

### 5.5 Recycled-number boundaries: why heuristic reassignment is left unresolved (`B03-R1`)

1. **Verified India telecom lifecycle vs Day observability:**
   - Under TRAI's **Telecom Consumers Protection Regulations, 2012** (consolidated through the 12th Amendment, March 2025, `CR_TCPR_28032025.pdf`): Regulation `11` bars deactivating a prepaid connection for non-usage for at least **90 days**; Regulation `12` (`Automatic Number Retention`) extends non-usage retention in 30-day increments via up to Rs. 20 deductions while balance exceeds Rs. 20; Regulation `13` provides postpaid **Safe Custody**; Regulation `14` bars reallocating a deactivated number during a minimum **15-day** reactivation grace period; and TRAI regulatory policy/clarifications reflect a **90-day** cooling period after permanent deactivation before reassignment to a new subscriber.
   - However, **Day cannot observe carrier deactivation, prepaid balance deductions, Safe Custody, or SIM reallocation via SMS OTP or app timestamps.** A legitimate user may remain inactive on Day for > 90 days while retaining their SIM.
2. **Explicit prohibition on unsupported heuristics:**
   - Day app inactivity (`> 90 days`), a new device, failing Google step-up, or a user clicking *"I'm the new owner / recycled number"* **never** proves carrier reassignment and **never** authorizes unlinking, archiving, or revoking a prior owner's account/sessions—whether that prior account is **recently active** or **dormant**, **Google-linked** or **phone-only**.
3. **Prerequisites before any future archival/reassignment mechanism could be approved (`D-022`):**
   - **Evidence required:** Verified operator/telecom disconnect, porting, or subscriber-tenure/reassignment signal from an authorized Indian telecom/data provider (requires `G-07` + privacy/legal review under `G-06`) showing disconnection **after** the prior user's `phone_verified_at`.
   - **Authorized actor:** Deterministic backend service acting on verified operator proof—never an unverified claimant UI button and never ad-hoc manual staff overrides without audited proof.
   - **Notice, dispute window & reversibility:** Prior notice over any secondary/in-app/Google channel (where bound) with a defined challenge/dispute window before permanent unlinking; reversible preservation of the prior `user_id` in `PHONE_REVERIFY_REQUIRED` (preserving `D-013` history for the legitimate owner if they return via Google) rather than silently deleting or overwriting `user_id`.
   - **Consequences:** Even if unlinked via verified proof, the new subscriber receives a **new `user_id`** (`AUTH_READY`, B02 `NOT_EVALUATED`) with **zero inheritance** of prior profile, `D-013` meetup history, or B02 status. Until such verified evidence exists, **automated reassignment remains explicitly unresolved (`D-022`)**.

---

## 6. India OTP delivery, lifecycle, rate-limiting, Play Integrity evaluation, and secrets (`D-023`)

> All thresholds, gateway design notes, and pre-gates below are **Proposed** (`D-023` remains **Deferred**; no CPaaS vendor, DLT registration, API calls, or spend are authorized without `G-07`).

### 6.1 India TRAI TCCCPR regulatory prerequisites vs implementation conventions (`B03-R5`)

| Layer | Verified Status / Source | What It Actually Requires or Means |
| --- | --- | --- |
| **1. TRAI Regulatory Mandate** | **TCCCPR 2018** (`6 of 2018`) as amended by **Second Amendment 2025** (`RG-25/(25)/2023-QoS`, `Regulation_12022025.pdf`, issued `2025-02-12`) & **Fourth Amendment 2026** (`Regulation_TCCCPR_04112026.pdf`). *(Second Amendment Reg. 1 commences 30 days after Official Gazette publication, or 60 days for Regs. 8, 17, 20(a)-(b), 21(b); Fourth Amendment Reg. 2 commences on Official Gazette publication, while Reg. 35A from Third Amendment commences on a separately Gazette-notified date. Exact Gazette publication date of the 12 Feb 2025 amendment was not separately verified on `egazette.gov.in`.)* | Before live India SMS OTP dispatch, Day must register on an Indian TSP DLT portal as a **Principal Entity (PE)**, register a compliant sender **Header** carrying the mandatory category suffix (`-T` Transactional, `-S` Service, `-P` Promotional, `-G` Government), and register exact **Content Templates** (plus PE-TM chain binding as required). Under the 2025 Second Amendment, **`-T` (Transactional)** is strictly defined around customer-initiated transactions within a **30-minute** window, whereas app-login OTPs fall under **`-S` (Service)** vs `-T` depending on approved TSP/DLT registration rules—do **not** assume legacy "Service Implicit" terminology or blanket `-T` classification without `G-07` DLT verification. |
| **2. Operator / CPaaS Conventions** *(unverified vendor API specifics)* | General Indian DLT/CPaaS practice (pending `G-07` vendor review) | Gateway APIs commonly accept entity/header/template parameters (often named e.g. `entity_id`/`dltEntityId`, `sender_id`/`dltHeaderId`, `template_id`/`dltTemplateId`) and DLT variable placeholders (commonly `{#var#}`). Exact field names, template character limits, and SMS Retriever hash rules depend on the selected CPaaS/TSP under `G-07`. |
| **3. Day Application Defaults** *(not Indian legal rules)* | Day security proposal (`D-023`) | 6-digit OTP, 5-minute validity, max attempts/resends, HMAC digest storage, and Android SMS Retriever / User Consent API (avoiding `READ_SMS`/`RECEIVE_SMS`). |

### 6.2 Deterministic OTP lifecycle and NIST SP 800-63B-4 alignment (`B03-R4`)

Day uses [**NIST SP 800-63B-4**](https://pages.nist.gov/800-63-4/sp800-63b.html) strictly as an external technical benchmark (not Indian law). Under **Sec. `3.1.3.3` and Sec. `3.2.9`**, PSTN SMS out-of-band authentication is a **Restricted Authenticator** requiring risk monitoring (SIM swap, porting), user notice, and alternative non-restricted options where applicable.

1. **Challenge binding tuple:** Every `otp_challenge` binds `(challenge_id, phone_e164, purpose, expected_user_id_nullable, expected_session_id_nullable, code_digest, expires_at, invalidated_at, consumed_at, challenge_attempts)`.
2. **Secret generation & validity (`Sec. 3.1.3.2`, `3.2.12`):** Generate 6 decimal digits via approved CSPRNG; expire at **`expires_at = now + 5m`** (strictly `<= 10m` per `Sec. 3.1.3.2` and accommodates rural SMS latency).
3. **Resend & mutation invalidation:** Issuing a new OTP for the same `(phone_e164, purpose)` or changing account phone/state **immediately invalidates** prior unconsumed challenges (`invalidated_at = now`).
4. **Atomic single-use verification (`Sec. 3.1.3.2`, `3.2.7`):** Verification executes inside a serialized lock / conditional atomic update (`WHERE challenge_id = :id AND phone_e164 = :p AND purpose = :purp AND expected_user_id IS NOT DISTINCT FROM :u AND consumed_at IS NULL AND invalidated_at IS NULL AND expires_at > now AND challenge_attempts < 5`), so parallel requests cannot double-consume one OTP or bypass attempt counters (`B05` distributed atomicity requirement using PostgreSQL transactions + Redis/DB counters, verified at `B05` implementation).
5. **Aggregate failure budgets (`Sec. 3.1.3.2`, `3.2.2` — NEVER reset on resend):**
   - **NIST `Sec. 3.1.3.2` explicitly mandates:** *"Generating a new authentication secret SHALL NOT reset the failed authentication count."*
   - Day enforces **both**: (a) **5 consecutive failed guesses per single `challenge_id`**, AND (b) an **aggregate counter of max 10 consecutive failed OTP attempts per `(phone_e164, purpose)` across all resends and parallel/sequential challenges** before triggering progressive verification lockout (e.g. 15m -> 1h cooldown), well below NIST `Sec. 3.2.2`'s `<= 100` upper bound.
   - Only a **valid completed OTP verification** on that `(phone_e164, purpose)` resets the aggregate failure counter (`Sec. 3.2.2`).
6. **Dispatch / SMS-pumping (AIT) caps (`D-023` / `G-07`):**
   - `60s` resend cooldown per `(phone_e164, purpose)` + max **5 dispatches / hour** and **10 / 24 hours** per `phone_e164` + IP/subnet token bucket + CPaaS spend circuit-breakers (`G-07`).
   - *Risk vs usability rationale:* A 6-digit space ($10^6$) capped at 10 consecutive guesses bounds brute-force probability to $\le 10^{-5}$ per lockout window while tolerating human entry typos; `5m` TTL + `60s` cooldown handles Indian carrier delivery jitter without inflating toll-fraud exposure.

### 6.3 Evaluated optional pre-gate: Google Play Integrity API (`B03-R7`)

**Status:** Evaluated **optional pre-gate** for Android OTP dispatch cost/bot defense—**not** a settled prerequisite (`D-023` / `G-07`). Based on official Android Play Integrity docs ([verdicts](https://developer.android.com/google/play/integrity/verdicts), [standard](https://developer.android.com/google/play/integrity/standard), [error codes](https://developer.android.com/google/play/integrity/error-codes), accessed `2026-11-26`):

1. **Verdict scope & strict limitation:** `deviceRecognitionVerdict` (`MEETS_DEVICE_INTEGRITY` default, `MEETS_VIRTUAL_INTEGRITY`, optional `MEETS_BASIC_INTEGRITY`, or empty `[]` on compromised/unrecognized builds) attests only app binary and Play-certified device/OS integrity. **It proves NEITHER account ownership NOR adulthood (`18+`).**
2. **Request binding:** Standard Integrity uses **`requestHash`** (up to **500 bytes**, SHA-256 of canonical request parameters such as action + timestamp/nonce + phone digest), echoed verbatim inside Google's signed token to bind verdicts to a single OTP request.
3. **Mandatory non-bot failure & missing-verdict handling:** Transient errors, quota exhaustion, or missing Play Services **must never be miscategorized as bot attacks**:
   - *Transient failures* (`NETWORK_ERROR -3`, `GOOGLE_SERVER_UNAVAILABLE -12`, `CLIENT_TRANSIENT_ERROR -17`, `CANNOT_BIND_TO_SERVICE -9`): retry client-side with exponential backoff; if persistent, route to tightened IP/phone rate limits rather than permanent account bans.
   - *Quota throttling* (`TOO_MANY_REQUESTS -8`): fall back smoothly to tightened server-side throttling and ops alerting without branding users as bots.
   - *Environment unsupported / outdated* (`PLAY_STORE_NOT_FOUND -2`, `PLAY_SERVICES_NOT_FOUND -6`, `API_NOT_AVAILABLE -1`, `PLAY_STORE_VERSION_OUTDATED -14`, `PLAY_SERVICES_VERSION_OUTDATED -15`, `APP_NOT_INSTALLED -5`): require explicit `D-023` / `G-07` product decision on whether non-Play devices are supported via tighter step-up/throttling or restricted.

### 6.4 Secrets, device/network metadata, and retention proposals (`D-019`)

- **OTP codes:** Never persisted or logged in plaintext; store `HMAC-SHA-256(pepper, challenge_id || ":" || phone_e164 || ":" || purpose || ":" || otp_code)` with rotating environment key, compared in constant time.
- **Device & network metadata inventory (`B03-R7` / `D-019`):**
  - *Play Integrity signed verdict token:* Verify signature & `requestHash` ephemerally in memory, **discard raw Google token immediately**, retain only coarse policy outcome/reason code if needed in security audit for a short TTL (proposed `7–30 days`, pending `D-019`).
  - *IP / subnet / rate-limit buckets:* Truncated subnet or keyed HMAC IP digest stored ephemerally in cache (proposed `24h` TTL) solely for anti-pumping throttling (`G-06`, `D-019`).
  - *Challenge & phone history tables:* Purge `otp_challenges` and `auth_challenges` **24 hours** after expiry/consumption; bound `phone_history_audit` (hashed `phone_e164` digest only) under `D-019` retention approval.

---

## 7. Proposed data inventory (conceptual only; no SQL/OpenAPI edits)

| Entity / Concept | Status | Purpose | Source | Readers | Proposed Retention (`D-019`) | Owner |
| --- | --- | --- | --- | --- | --- | --- |
| `users` (`id`, `display_name`, `status`) | Existing baseline | Stable identity & disablement | Server / Auth | Auth internally; public `display_name` when B02 `ELIGIBLE` | Account lifetime (`D-019`) | `B05` |
| `google_identities` (`user_id`, `issuer`, `subject`) | Existing baseline (`S-002` revised) | Unique Google binding without email | Verified OIDC ID token | Auth service only (**private**) | Until unlinked or deleted | `B05` |
| `user_phones` (`user_id`, `phone_e164`, `verified_at`) | **Proposed (`B03`)** | Mandatory unique verified phone (`D-004`) | Verified OTP | Auth internally; B02 only if separate MNO rail later approved | Until replaced, unlinked under approved policy, or deleted | `B04`/`B05` |
| `auth_challenges` | Existing baseline + operation binding | Single-use `nonce`, `purpose`, `expected_user_id`/`session_id` | Server CSPRNG | Auth service only | 24 hours (`D-019`) | `B05` |
| `otp_challenges` + aggregate failure counters | **Proposed (`B03`)** | HMAC OTP digest, `purpose`, actor/session bind, non-resetting attempt budgets | Server CSPRNG | Auth service only | 24h challenges; cooldown counters short-lived (`D-019`) | `B04`/`B05` |
| `sessions` & `refresh_credentials` | Existing baseline (`ADR 0004`) | 15m JWT, 7d rotating refresh, 30d cap, reuse family revocation | Auth service | Auth service only | Session expiry + 7d (`ADR 0004`/`D-019`) | `B05` |
| `phone_security_audit` (`user_id`, `phone_digest`, `event_type`, `occurred_at`) | **Proposed (`B03`)** | Change cooldowns, lost-phone notices, conflict telemetry | Auth service | Restricted security audit only | Bounded TTL (`D-019`) | `B05` |

---

## 8. Proposed future acceptance scenarios (not executed tests)

> Future acceptance specifications for `B04`/`B05` once `D-022`/`D-023` are resolved; **none of these have been executed**.

| Scenario ID | Scenario | Expected Outcome | Dependencies |
| --- | --- | --- | --- |
| `B03-ACC-01` | New user completes Google Sign-In (`sub_1`) without mobile verification and calls discovery, create plan, or B02 check | Stays in `PHONE_VERIFICATION_REQUIRED`; all B02 and product endpoints reject (`D-004`) | `D-022`, `B04` |
| `B03-ACC-02` | User completes Google + OTP (`AUTH_READY`), while B02 `eligibility_status = NOT_EVALUATED` | Auth succeeds; public visibility and all meetup features stay blocked by unresolved B02 gate | `D-020`, `D-021`, `D-022` |
| `B03-ACC-03` | New `google_sub` verifies OTP on `phone_e164` already bound to active `user_A` | Silent merge rejected (`409 phone_unavailable`); zero leakage of `user_A` data; `user_A` bindings untouched | `D-022`, `B04` |
| `B03-ACC-04` | User initiates OTP resends after 4 wrong attempts and enters 6 more wrong attempts on new `challenge_id` | Resend invalidates prior challenge **without** resetting aggregate failure counter (`10` max reached -> cooldown enforced) | `D-023`, `NIST Sec. 3.1.3.2` |
| `B03-ACC-05` | Pre-OTP `/auth/otp/request` probed for registered Google-linked, phone-only, and unregistered numbers | Identical timing-safe uniform response on all numbers; zero pre-OTP enumeration | `D-023`, `B04` |
| `B03-ACC-06` | User in `PHONE_REVERIFY_REQUIRED` (lost SIM, Google session) attempts plan writes, join requests, or public listing | All meetup writes, B02 eligibility checks, and public profile visibility stay blocked until unbound replacement phone verified | `D-022`, `B04` |
| `B03-ACC-07` | Compromised existing session calls `change_phone`, `link_google`, or `revoke_other_sessions` without fresh step-up challenge | Rejected even with valid refresh/access token; step-up token minted for `login` rejected for `change_phone` | `D-022`, `B04` |
| `B03-ACC-08` | Unverified caller clicks or requests reassignment on a dormant (>90d) phone-only or Google-linked account without operator proof | Heuristic unlinking/takeover refused; prior owner loses neither bindings nor sessions; zero prior history disclosed | `D-022` (`B03-R1`) |
| `B03-ACC-09` | Android Play Integrity returns `NETWORK_ERROR (-3)` or `TOO_MANY_REQUESTS (-8)` on OTP request | Client retries with backoff / server applies fallback rate-limit policy without labeling user as a bot | `D-023`, `G-07` |

---

## 9. Explicit human decision table (`D-022`, `D-023`)

| Decision ID & Question | Recommended Choice & Alternatives | Data / Privacy / Access / Cost Consequences | Conflicting or Changed Requirement | Work Unblocked by Approval | Work Remaining Blocked |
| --- | --- | --- | --- | --- | --- |
| **`D-022-A` Account Linking (`L1`):** Reject all silent auto-merges across Google and OTP? | **Recommended (`L1`):** Reject silent merges; require authenticated settings + fresh step-up bound to `(user_id, session_id, purpose)` to add/remove Google.<br>**Alt:** Permit OTP-only attachment onto unlinked accounts (rejected: SIM-swap hijack risk). | Prevents account hijacks across temporary SIM possession; users who created two separate accounts must abandon/delete one. | Preserves `D-004` & `D-022`. | Unblocks `B04` linking contracts & `B05` unique indexes. | `D-020`/`D-021` still needed for public profile & eligibility fields. |
| **`D-022-B` Lost-Google SMS Login vs SIM-Swap Guard & Recycled-Number Boundary:** Should OTP login on a `google_sub`-linked account allow recovering from lost Google without Google step-up, and keep automated reassignment unresolved? | **Recommended:** (1) Keep automated heuristic reassignment **unresolved** (no unlinking from inactivity/new device/claimant request without verified operator proof); (2) decide explicitly between **Option 1** (OTP login always enters `google_sub` account so lost Google recovers via SIM) vs **Option 2** (new-device OTP login on `google_sub`-linked accounts prompts Google confirmation under Stage-2 disclosure rules, protecting against SIM-swap). *(Must pick Option 1 or Option 2; cannot require lost Google to recover Google.)* | Preserves active & dormant accounts from heuristic stripping; Option 1 trades SIM-swap exposure for Google-loss recoverability, whereas Option 2 protects `google_sub`-linked accounts at the cost of making lost Google + new device unrecoverable unless recovery codes are added. | Surfaces NIST `Sec. 3.2.9` PSTN vs recovery trade-off cleanly. | Unblocks deterministic `login` and recovery state machine in `B04`. | Operator disconnect/reassignment integration (`G-07`) & optional recovery codes (`D-019`/`D-022`) stay closed/blocked. |
| **`D-022-C` `PHONE_REVERIFY_REQUIRED` & Unrecoverable Accounts:** Pause all writes & visibility when phone is lost, and confirm both-lost accounts are unrecoverable in MVP? | **Recommended:** Yes—strictly enforce `D-004` pause (block writes, B02, and visibility; decide `D-018`/`D-019` rule for any in-flight hosted meetup), and confirm unauthenticated support bypasses are forbidden (`NIST Sec. 4.2.2`).<br>**Alt:** Grace window without phone (violates `D-004`) or build recovery codes later. | Enforces `D-004` strictly and blocks social-engineered account takeovers. | Preserves `D-004` & `D-005`. | Unblocks `B04` gating middleware and error codes. | Implementation stays gated until `B04`/`B05`/`G-11`. |
| **`D-023` India SMS OTP Limits, Optional Play Integrity & `G-07` Quoting:** Approve proposed OTP lifecycle/aggregate failure caps, treat Play Integrity as optional pre-gate (or require it), and authorize zero-spend CPaaS/DLT quoting? | **Recommended:** Approve 5m TTL, single-use, 5/challenge & 10 aggregate failed guesses, 60s/5hr/24hr caps, evaluate Play Integrity as optional pre-gate with fallback error handling, and authorize zero-spend India CPaaS/DLT quoting (`G-07`).<br>**Alt:** Defer OTP quoting until `D-020`/`D-021` are decided. | Controls SMS pumping (`G-07`); clarifies `-S`/`-T` DLT category before contract; respects non-Play error codes (`-2`, `-3`, `-8`). | None (`D-023` Deferred; spending stays blocked under `G-07`). | Unblocks `D-023` vendor & DLT comparison + `B04` OTP endpoint schemas. | Paid CPaaS contracts, DLT entity spend, and live OTP sending stay blocked (`G-07`). |

---

## 10. Codex Cloud correction closure table (`B03-R1` – `B03-R8`)

| Finding | Correction Applied | Proposal Section & Primary Evidence | Unresolved / Remaining Decision |
| --- | --- | --- | --- |
| **`B03-R1`** | Removed all heuristic dormancy/new-device/claimant reassignment unlinking and "eliminates exposure" claims; documented TCPR `11`–`14` rules vs Day unobservability; left automated reassignment unresolved pending verified operator evidence, prior notice, dispute window, reversibility, and fresh `user_id` isolation. | Sec. `1.2(4)`, `5.5`; [CR_TCPR_28032025.pdf](https://www.trai.gov.in/sites/default/files/2025-03/CR_TCPR_28032025.pdf) Regs. `11`–`14`. | Exact `D-022` decision on whether future operator-signal reassignment is ever pursued (`G-07`). |
| **`B03-R2`** | Eliminated contradiction requiring lost Google credentials during Google recovery; removed unverified support closure bypass; added unified 6-case recovery/conflict matrix (`Google lost`, `phone lost`, `both lost`, `phone-only`, `new device`, `shared/changed/recycled`). | Sec. `5.4`; [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html) Sec. `4.2.2`. | Human choice in `D-022-B` between SMS recovery vs Google new-device step-up, plus optional recovery codes. |
| **`B03-R3`** | Documented actual Google OIDC discovery `claims_supported` (no `auth_time`) and Credential Manager silent/device-session limits; bound step-up challenges to `(user_id, session_id, purpose, operation_id)`; defined atomic compare-and-set & conflict rules (`B04`/`B05` design requirements). | Sec. `4.1`, `5.1`, `5.2`, `5.3`; [Google OIDC Discovery](https://accounts.google.com/.well-known/openid-configuration), [Credential Manager](https://developer.android.com/identity/sign-in/credential-manager-siwg-implementation). | `D-022` decision on acceptable `iat` freshness / phone-confirm rules; `B05` concurrency verification later. |
| **`B03-R4`** | Replaced `800-63-3` citations with exact **NIST SP 800-63B-4** sections (`3.1.3.1`–`3.1.3.3`, `3.2.2`, `3.2.7`, `3.2.9`, `3.2.12`, `4.1.2`, `4.5`, `4.6`); defined single OTP lifecycle with **non-resetting aggregate failure budgets** across resends and atomic single-use locks. | Sec. `6.2`; [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html). | Exact rate-limit parameters & distributed rate-limiter implementation (`D-023`, `B05`). |
| **`B03-R5`** | Removed inaccurate "Service Implicit" claim; cited TCCCPR 2018 + 2025 Second Amendment (`Regulation_12022025.pdf`) + 2026 Fourth Amendment (`Regulation_TCCCPR_04112026.pdf`) + TCPR 2025 (`CR_TCPR_28032025.pdf`) with commencement status and separated legal mandates, operator conventions, and Day defaults. | Sec. `5.5`, `6.1`; TRAI PDFs listed in Sec. `11`. | Independent Official Gazette publication date verification & exact `-S`/`-T` confirmation with TSP under `G-07`. |
| **`B03-R6`** | Consolidated one authoritative state & capability matrix across all states (`AUTH_READY`, `PHONE_REVERIFY_REQUIRED`, B02 gate, `D-013` history, B01 writes, auth ops) and added compromised-session step-up protections. | Sec. `3.2`; [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [NIST Sec. 4.1.2.1](https://pages.nist.gov/800-63-4/sp800-63b.html). | `D-018`/`D-019` rule for an active host entering `PHONE_REVERIFY_REQUIRED`. |
| **`B03-R7`** | Reframed Play Integrity as an **evaluated optional pre-gate** (not settled prerequisite); added `requestHash` (500-byte limit), explicit non-bot error-code handling (`-2`, `-3`, `-8`, `-9`, `-12`, `-14`, `-15`, `-17`), metadata/retention inventory, and explicit disclaimer (proves neither ownership nor adulthood). | Sec. `1.2(5)`, `6.3`, `6.4`; Android Play Integrity docs (`verdicts`, `standard`, `error-codes`). | `D-023` / `G-07` choice on Play Integrity requirement and non-Play fallback. |
| **`B03-R8`** | Replaced contradictory zero-disclosure claim with clear Stage-1 (pre-OTP strictly uniform) vs Stage-2 (post-OTP control conflict/step-up disclosure options and boundaries). | Sec. `4.2`. | `D-022` choice between Stage-2 Zero-Linkage vs Guided Google Prompt. |

---

## 11. Research sources and verification record

All primary sources below returned `HTTP 200` on **2026-11-26** with zero vendor onboarding, DLT registration, or live SMS sends.

| Complete URL | Type / Date | Verified Facts Used | Status & Limitations |
| --- | --- | --- | --- |
| `https://pages.nist.gov/800-63-4/sp800-63b.html` | NIST SP 800-63B-4 (US federal standard) | Sec. `3.1.3.1`–`3.1.3.3` (`<= 10m` validity, email prohibited for OOB, min 6 digits, generating new secret **SHALL NOT** reset failed count, PSTN SIM/channel rules), `3.2.2` (`<= 100` consecutive failures upper bound), `3.2.7` (single-use replay resistance), `3.2.9` (PSTN restricted authenticator, alternative/notice/risk checks), `4.1.2`/`4.1.2.1` (post-enrollment binding at max available AAL + independent notice), `4.2.2`/`4.2.3` (recovery without proofing & notifications), `4.5` (invalidation), `4.6`, `5.1` (sessions) | `HTTP 200` (cited strictly as technical security benchmark, not Indian law) |
| `https://accounts.google.com/.well-known/openid-configuration` | Google OIDC discovery metadata (retrieved `2026-11-26`) | `issuer`, `jwks_uri`, and `claims_supported` (`aud, email, email_verified, exp, family_name, given_name, iat, iss, name, picture, sub`); confirms `auth_time` is absent from `claims_supported` | `HTTP 200` |
| `https://developer.android.com/identity/sign-in/credential-manager-siwg-implementation` and `https://developers.google.com/identity/gsi/web/guides/verify-google-id-token` | Android / Google Identity docs (accessed `2026-11-26`) | Credential Manager `GetGoogleIdOption`, `setNonce()`, server verification of `aud`, `iss`, `exp`, `sub` | `HTTP 200` |
| `https://developers.google.com/identity/sms-retriever/overview` and `https://developer.android.com/identity/sms-retriever` | Google / Android SMS Retriever docs (accessed `2026-11-26`) | SMS Retriever (app hash) and SMS User Consent avoid `READ_SMS`/`RECEIVE_SMS` permissions | `HTTP 200` |
| `https://developer.android.com/google/play/integrity/verdicts`, `https://developer.android.com/google/play/integrity/standard`, and `https://developer.android.com/google/play/integrity/error-codes` | Google Play Integrity official docs (accessed `2026-11-26`) | `deviceRecognitionVerdict` (`MEETS_DEVICE_INTEGRITY`, `MEETS_VIRTUAL_INTEGRITY`, `MEETS_BASIC_INTEGRITY`, empty array meaning), `requestHash` (500-byte limit), error codes `-1` through `-100` (`-2`, `-3`, `-6`, `-8`, `-9`, `-12`, `-14`, `-15`, `-17`) | `HTTP 200` |
| `https://www.trai.gov.in/sites/default/files/2025-02/Regulation_12022025.pdf` | TRAI TCCCPR (Second Amendment) Regulations, 2025 (`RG-25/(25)/2023-QoS`, `2025-02-12`) | 30-day / 60-day post-Gazette commencement provisions, standardized `-T`/`-S`/`-P`/`-G` sender-ID suffixes, 30-minute window for Transactional (`-T`) vs Service (`-S`) classification | `HTTP 200` (exact Gazette publication date not independently verified on `egazette.gov.in`; specific gateway API field names like `dltTemplateId` are CPaaS conventions deferred to `G-07`) |
| `https://www.trai.gov.in/sites/default/files/2026-11/Regulation_TCCCPR_04112026.pdf` | TRAI TCCCPR (Fourth Amendment) Regulations, 2026 (`09 of 2026`) | Immediate Official Gazette commencement for amendment text; Reg. `35A` (Third Amendment) commences on separate Gazette-appointed date | `HTTP 200` |
| `https://www.trai.gov.in/sites/default/files/2025-03/CR_TCPR_28032025.pdf` | Consolidated TRAI TCPR 2012 (updated till 12th Amendment, March 2025) | Reg. `11` (`90 days` minimum non-usage protection), Reg. `12` (`Automatic Number Retention` Rs. 20 / 30-day extension), Reg. `13` (postpaid `Safe Custody`), Reg. `14` (`15-day` minimum reactivation grace period before allocation) | `HTTP 200` (90-day post-deactivation cooling-off period before reallocation cross-checked via secondary TRAI regulatory/court reporting pending direct TRAI Direction archival check) |
