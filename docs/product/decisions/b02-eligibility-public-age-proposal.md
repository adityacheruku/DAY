# B02 — Eligibility (18+) and Public-Age Design Proposal

> **Status: Proposed; awaiting human decisions.** Prepared under `AP-020` on 2026-11-26 (revised against Codex Cloud review findings `B02-R1`–`B02-R8` and the user-stated **India** release context). This packet makes no policy approval, selects no vendor, and authorizes no data collection, implementation, spending, or OpenAPI/schema edits. `D-020` and `D-021` remain **Blocked** until human decisions resolve them.

## 1. Executive recommendation and assurance target

### 1.1 Premise, separation of processing layers, and India release context

Day's user-stated launch market is **India** (requiring formal launch-country gate closure under `D-015`). Evaluating adulthood assurance requires separating four distinct concerns that earlier drafts conflated:

1. **Data collected or processed by Day:** Only approved attributes (`display_name`, `google_sub`, verified mobile number under `D-003`/`D-004`) plus any proposed eligibility metadata; no DOB, ID documents, photos, or biometrics without `G-02`/`G-04`.
2. **New processing initiated at an external provider:** Inputs transmitted by the user or Day to a third-party processor during verification (for example, card PAN/CVV/DOB, OAuth consent, or document images).
3. **Existing historical records at an issuer, bank, or operator:** Historical KYC already performed when the user opened a bank account, SIM subscription, or national eID. Historical KYC does not itself violate Day's collection rules if Day neither triggers new forbidden collection nor receives prohibited attributes, though its reliability and data-protection compliance require review (`G-04`).
4. **Local device authentication:** OS-level screen lock or biometric unlock inside a third-party wallet or banking app on the user's phone is separate from Day collecting or performing biometric onboarding (`D-005` bars Day from biometric onboarding, face recognition, or selfie verification).

Day does **not** require global coverage in MVP, zero eventual vendor spend (paid services are **gated** by `G-07`, not permanently prohibited), or a blanket ban on external issuers having performed historical KYC. What blocks immediate selection is the intersection of **regional readiness in India**, **pending policy approvals (`D-015`, `D-020`, `G-02`, `G-04`, `G-07`)**, and **unverified commercial API availability**.

### 1.2 Proposed assurance target (before selecting methods)

Before choosing any mechanism, Day must define what "18+ assurance" means for a companion-meetup app under `D-002`/`D-005`:

- **Target threshold:** Establish with higher confidence than self-declaration, Google login, or SMS OTP (`D-002`, `D-004`) that an account is associated with an adult aged **18+**, while preserving Day's prohibition on selfies/facial biometrics (`D-005`) and minimizing raw PII at Day (`G-02`).
- **Evidence-to-user binding:** Any remote non-biometric method faces a structural gap between *control of an authenticated account/SIM/card* and *the physical person using the phone*. Acceptable residual risk (for example, intentional credential sharing within a household vs casual minor self-signup) is a **human policy choice (`G-04`)**, not an assumed threshold.
- **No invented error metrics:** No false-acceptance or false-rejection rates are claimed here because Day has run no live trials and vendor-wide benchmarks are not independently audited for India.
- **Weakest-link rule:** Offering a multi-method cascade lowers overall assurance to the **weakest accepted fallback** if a minor can freely choose the weaker rail (for example, using a parent-owned family-plan SIM under MNO checks or a supplementary card without holder verification). Therefore, any secondary method must either achieve comparable assurance or trigger an explicit policy decision on residual risk.
- **Unsupported users & accessibility:** Any single financial or document rail will exclude some legitimate adults in India (for example, adults without a credit card, without a SIM registered in their own legal name, or without smartphone NFC/DigiLocker access). Day must pair any primary rail with an explicit **unsupported-user policy** (either a comparable alternative check or a bounded non-bypassable support/review policy under `D-018`/`G-04`).

### 1.3 Smallest defensible MVP recommendation for India (conditional on missing evidence)

**No single off-the-shelf, commercially verified, non-biometric API in India can be recommended for blind activation today** without first resolving two empirical gaps and two human policy gates:

- **Why EU/US-centric rails do not work as MVP for India:** The **EU Age Verification Blueprint** (`eu-digital-identity-wallet`) relies on EU Member State Attestation Providers and eIDAS Trusted Lists—inapplicable to Indian residents. **Google Play Age Signals API (`0.0.6`)** triggers `MANDATORY_SHARING` and `TIER_C`/`TIER_D` verification only in jurisdictions with statutory app-store verification laws (for example, US-TX); in India today it yields at best optional user-shared `TIER_A` (self-declared) or `NOT_SHARED`. **Indian UPI and standard savings/debit accounts** also do not prove 18+, because RBI Circular `RBI/2025-26/26` (2025-04-21) permits minors aged 10+ to open and independently operate bank accounts, and NPCI UPI Circle supports delegated minor payments.
- **Smallest defensible MVP candidate path for India (Single Regional Primary + Explicit Unsupported-User Policy, rather than an unvetted cascade):**
  1. **Confirm India launch market (`D-015`).**
  2. **Evaluate one primary non-biometric India rail (in priority order, subject to `G-04` + `G-07`):**
     - **Candidate 1A — DPDP Rule 10 / DigiLocker Attribute-Only or Virtual-Token 18+ Check:** Verify directly with MeitY / API Setu whether an attribute-only `over_18` or virtual-token endpoint exists for private relying parties without pulling Aadhaar XML / PAN (which expose DOB, gender, address, and Base64 photo—conflicting with `D-005`/`G-02`).
     - **Candidate 1B — Indian MNO CAMARA `kyc-age-verification` (`r2.3`) via GSMA Open Gateway (Airtel / Jio / Vi):** Reuses Day's mandatory verified mobile number (`D-004`). *Missing evidence:* verify commercial production availability and per-call tariffs in India (GSMA India's joint announcement covers Number Verification and SIM Swap; `kyc-age-verification` is a Sandbox API specification whose live Indian carrier coverage is unverified) and obtain `G-04` acceptance of contract-holder vs actual-user residual risk (family/corporate SIMs).
  3. **If neither 1A nor 1B is commercially available without exposing raw DOB/documents to Day:** Do **not** hide behind an insecure fallback. The human must explicitly choose one of three paths under `G-01`/`G-02`/`G-04`/`G-07`:
     - **(Option H1)** Approve a **single accredited processor-hosted DigiLocker/PAN verification** under `G-02`/`G-04`/`G-07` where the processor handles transient document/DOB parsing and returns only `over_18` + an opaque status to Day (checking `D-005` because Aadhaar XML contains a portrait photo), OR
     - **(Option H2)** Approve a **primary credit-card 18+ authorization** under `G-04`/`G-07` (and `G-02` if the chosen processor collects DOB, as Yoti's credit-card flow does) with an explicit unsupported-user policy acknowledging high exclusion of debit-only/unbanked Indian young adults, OR
     - **(Option H3)** Revisit `D-002` or `D-005` under `G-01`/`G-02`.

**Confidence & limitations:** High confidence on API mechanics verified directly from Android Developers (`0.0.6`), CAMARA `kyc-age-verification` (`r2.3` / `v0.3.0`), EU AV Blueprint (`v1.0.6` and `main` `8b97287`), and RBI `2025-26/26`. Unverified/unavailable evidence: live commercial availability and tariffs for Indian MNO `kyc-age-verification`, exact API Setu virtual-token schema/availability, Yoti SPA doc internals/enterprise pricing, and India-applicable Stripe Identity per-check pricing.

---

## 2. Requirements and decision traceability

| Requirement / Gate | Source | Impact on B02 Design |
| --- | --- | --- |
| Minimum age 18+; self-declared age, Google, OTP do not prove adulthood | [decision-register.md](../../governance/decision-register.md) `D-002`, `D-004`; [requirements.md](../requirements.md) `ID-01`, `ID-03`, `ID-04` | Disqualifies self-declaration, T&Cs, Google-only, and SMS OTP as 18+ assurance. |
| Public profile attributes are name and age only; no photo | `D-003`, `PF-01`, `S-004` | Preserves integer `age` alongside `display_name`; bars age bands, birth year, photos, and verification badges unless `G-06` approves a change. |
| Phone numbers, Google subjects, sessions, verification details stay private | `D-003`, `D-004`, `G-06`; [privacy-and-security.md](../../security/privacy-and-security.md) | Assurance state, method refs, receipts, cooldowns, and review cases stay private and never leak into public endpoints or logs. |
| No face recognition/verification, biometrics, photos, gender inference; no DOB/documents/extra PII without gate | `D-005`, `G-02`, `G-03` | Bars Day-initiated facial age estimation and selfie matching (`D-005`). Processor-side DOB/document/ID-number collection triggers `G-02`/`G-04`. |
| User-stated India release (`D-015` formal closure pending) | User instruction (2026-11-26); `D-015` | Evaluates India-applicable rails (DPDP Rule 10 / DigiLocker, Indian MNOs, RBI banking/card rules); eliminates EU-only assumptions as India MVP. |
| Moderation/appeals, retention/deletion, paid services gated | `D-018`, `D-019`, `G-04`, `G-05`, `G-07` | All cooldowns, review operations, retention windows, and vendor spending remain **Proposed** only. |
| Google + mandatory mobile OTP; linking/recovery/provider unresolved | `D-004`, `D-022`, `D-023` | B03 owns auth sequencing, linking, recovery, and recycled-number handling; B02 defines eligibility-coupling points only. |
| Frozen historical specs non-implementation-ready | [openapi.yaml](../../api/openapi.yaml), [database-design.md](../../data/database-design.md), [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [ADR 0007](../../adr/0007-private-coordination-and-minimal-data.md) | B02 makes no wire-schema or SQL edits; B04/B05 consume approved B02/B03 decisions later. |

---

## 3. Alternatives and evidence comparison

### 3.1 Candidate comparison across processing layers

| Candidate | Day-side data | New external provider processing | Historical issuer/operator records | Local device auth | Regional availability (India) | Verdict against unamended rules |
| --- | --- | --- | --- | --- | --- | --- |
| **B1. Self-declaration** | Claimed age / checkbox | None | None | None | Global | **Fails `D-002`/`ID-04`** (baseline only) |
| **B2. Google Sign-In + SMS OTP** | Google `sub`, phone | OIDC + SMS delivery | Google account / SIM | Optional Google prompt | Global | **Fails `D-002`/`D-004`** (baseline only) |
| **A. Google Play Age Signals API (`0.0.6`)** | `ageRangeSource`, `ageLower`/`ageUpper`, `installId`, `significantChange*` | Google Play runtime check | Google account, Family Link, Play billing/ID/selfie (if previously verified) | Device Google account | In India: **no `MANDATORY_SHARING`** (`TIER_A` self-declared or `NOT_SHARED`) | **Insufficient in India**; regulated-region `TIER_C`/`TIER_D` uses ID/selfie/card |
| **B. EU AV Blueprint (`v1.0.6` / `8b97287`) & EUDI Wallet** | ZKP or ISO mDoc `age_over_18` + `session_transcript` | None at presentation | National eID / passport / bank / SIM at EU Attestation Provider | Device PIN / local biometric unlock of AVI | **Unavailable in India** (EU Trusted List / eIDAS) | **Not viable for India MVP** |
| **C. CAMARA `kyc-age-verification` (`r2.3` / `v0.3.0`)** | OAuth token (3-legged) or E.164 `phoneNumber` (2-legged) + `ageThreshold: 18` | MNO / aggregator API lookup | Telco SIM-KYC (historical ID/credit check) | Subscriber OAuth/CIBA consent | Spec is Sandbox; **Indian carrier availability/pricing unverified** | **Candidate 1B** if live in India & `G-04`/`G-07` accept family-SIM risk |
| **D. DigiLocker / API Setu (India)** | OAuth token + consent scope | API Setu / DigiLocker redirect | UIDAI Aadhaar / Income Tax PAN / MoRTH DL | DigiLocker OTP / PIN | **High in India** (standard doc pull); **virtual-token 18+ API unverified** | Standard doc pulls expose DOB/gender/photo (**`G-02`/`D-005` conflict**); attribute-only token is **Candidate 1A** if available |
| **E. Indian UPI / Minor Bank Account vs Open Banking** | Payment/bank token | Bank/NPCI redirect | Bank KYC | Bank app PIN / device lock | High in India (UPI/accounts), **no standard 18+ Open Banking age API** | **UPI/savings accounts fail 18+** (RBI allows age 10+); not an 18+ proof |
| **F. Credit Card Auth (e.g., Yoti credit-card example)** | Tokenized pass/fail + receipt ref | **Yoti collects name, DOB, postcode, PAN, CVV** + temporary hold (e.g., 30p) | Card-issuer 18+ KYC | 3DS / OTP | Primary cards require 18+ in India; **excludes most young/unbanked adults** | **Option H2 only** (`G-04`/`G-07` + `G-02` for DOB at processor + exclusion policy) |
| **G. Database / ID-Number Lookup (e.g., Stripe ID Number)** | Name, DOB, ID/SSN forwarded to vendor | Vendor DB / bureau lookup | Credit bureau / gov registry | None | Stripe ID-number lookup is **US SSN only** (other Indian PAN/Aadhaar APIs exist via partners) | **Conflicts with `D-005`/`G-02`** (collects DOB + national ID) |
| **H. Doc-Only vs Doc+Selfie / Facial Estimation (Stripe / Yoti)** | Session ID / pass-fail | Gov ID scan (+ live selfie for biometric modes) | Gov issuer | Camera capture | Broad | **Biometric modes barred by `D-005`**; doc-only conflicts with `G-02` and lacks holder binding |

### 3.2 Detailed primary-source audit of key mechanisms

#### Candidate A: Google Play Age Signals API (`com.google.android.play:age-signals:0.0.6`, Nov 2026)
- **Exact API mechanics (`B02-R3`):** In version `0.0.4` (July 2026), `userStatus` was **deprecated and removed**; current `0.0.6` (November 2026) uses a three-step workflow via `AgeSignalsManager`:
  1. Optional `getApplicableAgeFeatures()` returns `ApplicableAgeFeaturesResult.features()`. `ApplicableAgeFeature.MANDATORY_SHARING` (`1`) is returned **only** for users in regions with statutory app-store age-sharing laws; an empty set (`[]`) is returned for all other users.
  2. `requestAgeSignalsAccess(Activity)` returns `AgeSignalsAccessResult.ageSignalsStatus()`: `SHARED` (`1`), `NOT_SHARED` (`2`), or `VERIFICATION_REQUIRED` (`3`). In mandatory US states, no in-app consent prompt appears—users verify in the Play Store if `VERIFICATION_REQUIRED`. Outside mandatory jurisdictions, sharing depends on user/parent preference (`Ask before sharing` prompt, `Always Share`, or `Never Share`).
  3. Only when `SHARED` does `checkAgeSignals()` return `AgeSignalsResult`, exposing `ageLower()`, `ageUpper()` (`0..18`, `null` upper for `18+`), `ageRangeSource()`, `significantChangeStatus()` (`APPROVED`, `PENDING`, `DECLINED`, `null`), `significantChangeApprovalDate()`, and `installId()` (for supervised installs).
- **`ageRangeSource` (`AgeRangeSource`) semantics:**
  - `TIER_A` (`1`): *"Unsupervised, self declared"* (*"User has provided their age information to Google. Google may or may not have confirmed this information."*).
  - `TIER_B` (`2`): *"Supervised user (i.e. the guardian attests to the user's age range)."*
  - `TIER_C` (`3`): *"Unsupervised, estimated"* (*"assessed by using credit card, email address, selfie assessment, Government ID, or Tax ID"* — **returned only in mandatory verification regions such as US-TX**).
  - `TIER_D` (`4`): *"Unsupervised, verified"* (*"checked by using a combination of Government ID and selfie assessment, or Digital ID"* — **returned only in mandatory verification regions**).
  - `null` when `ageSignalsStatus` is `NOT_SHARED` or `VERIFICATION_REQUIRED`.
- **Terms & limitations:** Play Age Signals Terms (last modified Oct 2025) restrict usage strictly to providing age-appropriate content/experiences in compliance with laws and prohibit advertising, marketing, profiling, or analytics. Separately, Google Account Help (`support.google.com/accounts/answer/1333913`) describes verification (ID, credit card, or region-dependent selfie; 14-day grace / 30-day deletion) when Google flags an account as potentially underage—it does **not** guarantee `TIER_C`/`TIER_D` Play responses for general Indian users.
- **Pricing:** Direct API calls are free per Google Play documentation (`developer.android.com/google/play/age-signals/overview`).
- **Sufficiency to grant access:** **Insufficient for India MVP.** Outside mandatory-sharing regions, adult users can decline sharing (`NOT_SHARED`) or return `TIER_A` (self-declared), and `TIER_C`/`TIER_D` where available can involve selfie assessment or ID checks.

#### Candidate B: EU Age Verification Blueprint (`av-doc-technical-specification` `v1.0.6` & commit `8b97287`) vs Generic OpenID4VP / Wallets
- **Specification separation (`B02-R4`):** Claims below distinguish the specific EU blueprint from generic OpenID4VP or commercial digital wallets:
  - In **tagged release `v1.0.6`** (`febecb892435c544e539f44d0adefd580076dd3e`), the EU blueprint defines OpenID4VCI issuance and OpenID4VP + W3C Digital Credentials API presentation of **ISO/IEC 18013-5 mDoc** `age_over_18` (`bool`) credentials in single-use batches (30 recommended, 3-month max validity/re-issuance), with **ZKP listed under `Section 7. Experimental features`** and revocation, RP trusted lists, and LoA "high" explicitly **out of scope** in Annex A.
  - On **`main` commit `8b9728752bd8d8eede6077ade4be8900949de2d9` (2026-09-02)** (untagged post-`v1.0.6` work), Section 7 promotes the Frigo & shelat ECDSA ZKP circuit (`doi:10.62056/a3qjmpgxq` / `google/longfellow-zk`) verifying AP signature, `age_over_18 == true`, `deviceKey` MSO authentication over `session_transcript`, and validity period, with fallback to plain ISO mDoc on unsupported devices.
  - Generic OpenID4VP / selective-disclosure wallets (without ZKP or single-use batch issuance) do **not** automatically guarantee unlinkability or anti-correlation; issuer signatures and persistent credential keys can remain linkable across relying parties unless specifically designed otherwise.
- **India verdict:** **Not applicable to an India launch**, as onboarding requires EU Member State eIDs, Schengen/ICAO passports validated by EU APs on the Commission Trusted List, or EU-recognized bank/MNO onboarding.

#### Candidate C: GSMA Open Gateway / CAMARA `kyc-age-verification` (`r2.3` / `v0.3.0`)
- **Pinned specification (`B02-R3`):** Release **`r2.3`** (published `2026-11-20`, commit `d13c01c038816d1097e58f87655a3be939974070`, API `v0.3.0`, **Sandbox API Repository**).
- **Exact semantics:** `POST /verify` checks whether the **contract holder** of the mobile subscription has `age >= ageThreshold` (`integer 0..120`, though local regulations/onboarding may restrict allowed values via `400 OUT_OF_RANGE`).
- **Response schema & types:**
  - `ageCheck`: **string enum** `"true"` | `"false"` | `"not_available"` (not a JSON boolean).
  - Optional: `verifiedStatus` (`boolean` — whether checked against an accepted ID document, or in some countries credit-check/other mechanism), `identityMatchScore` (`integer 0..100`), `contentLock` (`"true"|"false"|"not_available"`), `parentalControl` (`"true"|"false"|"not_available"`). When `ageCheck` is `"not_available"`, `verifiedStatus` and `identityMatchScore` are omitted.
  - Optional request identity attributes (`idDocument`, `name`, `birthdate`, `email`, etc.) only affect `identityMatchScore`; they **never** change the contract-holder subject of `ageCheck`. Day must **not** send these unapproved fields (`D-005`/`G-02`).
- **Authorization & `phoneNumber` rules:**
  - **2-legged token** (only when agreed between provider and consumer): explicit E.164 `phoneNumber` **MUST** be supplied (`422 MISSING_IDENTIFIER` if absent).
  - **3-legged token** (user consent/OIDC, **mandatory per spec** where personal data and user opt-in/opt-out apply): phone number is derived from the access token and `phoneNumber` **MUST NOT** be sent (`422 UNNECESSARY_IDENTIFIER` even if identical!).
- **Specification vs Indian carrier reality:** GSMA's India announcement (`gsma.com`, Airtel/Jio/Vi) highlights federated **Number Verification** and **SIM Swap** APIs; **commercial production availability, prepaid/postpaid `not_available` rates, and aggregator pricing for `kyc-age-verification` across Indian carriers are unverified** (`G-07` quote & coverage check required).
- **Sufficiency & residual risk:** Even with `ageCheck == "true"`, CAMARA verifies the **contract holder**, not the device user—minors on parent-registered Indian SIMs pass unless mitigated or explicitly accepted under `G-04`.

#### Candidate D: India DigiLocker / API Setu & DPDP Rules Context
- **Primary evidence:** API Setu Partner Portal (`partners.apisetu.gov.in`) and API Setu blog (`blog.apisetu.gov.in/kyc-benefits-with-apisetu-gateway/`) confirm OAuth 2.0 user-consent integration for Aadhaar/PAN/DL pulls. Standard Aadhaar XML / PAN schemas include **exact DOB, full legal name, and (for Aadhaar) gender and Base64 photograph**.
- **Privacy & policy conflict:** Standard DigiLocker document pulls transmit DOB, gender, and photo, conflicting with `D-005`/`G-02`. While India's DPDP Rules (Rule 10) contemplate Digital Locker / virtual-token verification of age/guardianship (and the MeitY PDF URL `.../2025/11/Digital-Personal-Data-Protection-Rules-2025.pdf` returned `404` during verification—documented in Section 9), a commercially available, attribute-only `over_18` virtual-token API on API Setu for private relying parties is **unverified**.

#### Candidate E: Indian Banking, UPI, and Credit Card Checks
- **Bank accounts & UPI fail 18+:** RBI Circular `RBI/2025-26/26 DOR.MCS.REC.17/01.01.003/2025-26` (2025-04-21) permits minors aged **10+** to open and independently operate savings/term-deposit accounts (with fresh KYC required upon turning 18), and NPCI's UPI Circle allows delegated minor UPI usage. No standard India-wide Open Banking `over_18` attribute API (comparable to UK Open Banking attribute providers) is verified.
- **Concrete card-check example (`B02-R8`) — Yoti Credit Card Check:** Yoti's credit card verification (`developers.yoti.com/age-verification/credit-card`) asks users to submit **name, date of birth, postcode, PAN, and CVV**, places a **temporary micro-authorization hold** (for example, `30p` in UK docs), and cancels the hold once checked; Yoti returns a token/pass-fail result to the relying site. *Note:* This proves card-check implementations cannot be assumed "DOB-free" or cost-free—Yoti explicitly collects DOB at the provider, card holds can take issuer settlement time to clear from a user's statement, supplementary/add-on cards exist, and Indian credit card penetration leaves many 18–24 adults excluded.
- **Concrete DB/ID example — Stripe Identity:** `docs.stripe.com/identity/verification-checks` confirms Document checks, Selfie checks (biometric face matching—barred by `D-005`), and ID Number checks (US SSN + Name + DOB—US-only and barred by `G-02`). Direct static fetch of `stripe.com/us/identity` and `stripe.com/pricing` (geo-routed from host IP) did not render flat USD per-check numbers in static HTML, so India pricing is marked **unverified / quote required (`G-07`)**.

#### Regulatory benchmarks (jurisdictional scope noted per `B02-R8`)
- **UK Ofcom (`Statement: Age Assurance and Children's Access`, Jan/Apr 2025; HEAA PDF updated Oct 2026) & UK ICO (`Children's Code` updated Opinion, Jan 2024):** **UK statutory guidance** (Online Safety Act 2023 / UK GDPR), **not Indian law**. Cited strictly as an independent technical benchmark establishing why self-declaration, debit cards, and T&Cs fail, and why fairness/inclusion for unbanked users and data minimization matter.

---

## 4. Privacy, replay, session binding, and deduplication (`B02-R4`)

| Candidate | Captured-response replay protection | Session / account binding | Confidence about presenting person | Fresh presentations across multiple Day accounts |
| --- | --- | --- | --- | --- |
| **EU AV Blueprint (`v1.0.6` / `8b97287`)** | Server-generated challenge `nonce` / `session_transcript` verified inside mDoc/ZKP | Binds presentation to a Day-issued `attempt_id` + nonce bound to Day `user_id`/`sid` | Device-key MSO signature proves possession of the enrolled AVI; does not stop physical device handoff | **Allowed by design:** Single-use batch (30) and ZKP are **unlinkable**; receipt digests **cannot** block one person creating multiple Day accounts |
| **CAMARA `kyc-age-verification` (`r2.3`)** | OAuth 3-legged state/PKCE + `x-correlator` + server attempt tracking | Ties check to the Day user's verified mobile number (`D-004`/`B03`) | Proves subscriber contract age, **not** whether the device user is the contract holder (family SIMs pass) | **Linkable via phone number** (`B03` handles one-account-per-phone rules, not the receipt hash alone) |
| **DigiLocker OAuth (`API Setu`)** | OAuth 2.0 `state` / PKCE + short-lived authorization code | Ties OAuth redirect session to Day `user_id`/`sid` | Proves user controls the DigiLocker/Aadhaar OTP session; vulnerable to consented proxy use | **Linkable only if a persistent identifier is returned** (which broadens PII under `G-02`); an unlinkable virtual token would **not** prevent multi-accounting |
| **Credit Card Auth (e.g., Yoti)** | Server session ID + one-time provider callback signature/token | Ties provider session to Day `user_id`/`sid` | Proves control of card details + 3DS; borrowed parent/add-on cards can pass | Card fingerprint/token is **linkable personal financial data** (`G-02`/`G-06`); still does not prove unique human identity |

**Key privacy & security clarifications (`B02-R4`):**
- A server **nonce** prevents *captured-response replay* and binds an external callback to an active Day attempt; **it never proves human identity**.
- Any **linkable receipt identifier or keyed digest** (for example, `provider_tx_id_digest` or `subject_token_hash`) is **personal data** because it links verification events to a Day `user_id`.
- Unlinkable presentations (ZKP / single-use batch tokens) **cannot** support cross-account deduplication via receipt digests. Day relies on `B03` verified-phone uniqueness (`D-004`) rather than pretending an eligibility receipt prevents multi-accounting.

---

## 5. Proposed public-age model (`D-021` / `B02-R5`)

### 5.1 Separating declared public age from 18+ threshold assurance

A threshold result (`over_18 = true`) never verifies an exact integer age (`24` vs `25`). Meanwhile, `D-003` mandates **name and age only**—Day must **not** replace `age` with an age band, expose birth year or DOB, or display a "verified adult" badge.

### 5.2 Provenance models and missed-confirmation policies

- **Why exact automatic increments fail without DOB:** Without storing DOB (or birth month/year, which approximates DOB), Day cannot know which day a user turns a year older. Moreover, **optional reminders can be ignored indefinitely**, leaving a static age arbitrarily stale over multiple years.
- **Model `P1` (Recommended minimal baseline under no-DOB rule):** User enters an integer `declared_age` (`>= 18`; optional sanity ceiling such as `120` is a **proposed validation bound** awaiting `D-021` confirmation, not a biological rule) during onboarding/profile edit, recorded with `age_confirmed_at`. Public UI renders `Name, Age` plainly with **no** verified badge.
- **Explicit proposed policies for missed annual age confirmation (choose one under `D-021` / `G-06`):**
  - **`C1` — Soft prompt only:** Non-blocking annual reminder; zero access restriction. *Consequence:* High convenience, but **unbounded age staleness** if ignored indefinitely.
  - **`C2` — Hide public age/profile from discovery after grace period (Proposed default if accuracy matters):** After `365 + grace` days without confirmation, hide profile from new plan discovery/requests until user confirms/updates integer age (`P1`). *Requires `G-06` & `D-021` approval*, since `D-003` couples profile display to `name + age`.
  - **`C3` — Pause new plan creation/joins until confirmed:** Stronger enforcement; requires `G-05` + `D-021` approval.
- **Alternative `P2` (Requires `G-02` DOB override):** Collect and store private `date_of_birth` at Day to compute exact integer age automatically on birthdays without drift. **Blocked by `D-005` / `G-02`.**

---

## 6. Complete data, transient processing, and operations inventory (`B02-R7`)

> All proposed entries below are **Proposed** only—none are approved schemas, wire fields, or active retention policies (`D-019`, `D-020`, `D-021`).

| Item / Operation | Purpose | Source | Linkage | Access / Readers | Proposed retention / deletion | Transient processing & approval deps |
| --- | --- | --- | --- | --- | --- | --- |
| `user_id`, `display_name`, `google_sub`, `verified_phone` | Existing identity, public name, mandatory phone (`D-003`/`D-004`) | Auth / B03 | Primary key | Internal auth (`user_id`/`google_sub`/`phone`); Public (`display_name`) | Account lifetime (`D-019`) | Managed in B03 (`D-022`) |
| `declared_age`, `age_confirmed_at` | Public integer age & confirmation freshness check | User input (`>=18`); server UTC | `user_id` | Public when `ELIGIBLE` (`declared_age`); private self/backend (`age_confirmed_at`) | Cleared/anonymized on account deletion (`D-019`) | No DOB (`D-021`, `G-06` for `C2`) |
| `eligibility_attempts` (`attempt_id`, `state_nonce_digest`, `method_ref`, `started_at`, `expires_at`, `outcome_status`) | In-flight reconciliation, replay defense, idempotency | Server + provider callback | `user_id` + `sid` | Backend eligibility service only | Short TTL (e.g., 24h–7d after terminal state) (`D-019`) | Transient redirect/callback tokens discarded immediately (`D-020`) |
| `eligibility_status`, `eligibility_method_ref`, `eligibility_checked_at`, `eligibility_expires_at` | Gate plan/join access & trigger recheck | Eligibility state machine | `user_id` | Backend guard + self-view (never peers) | Account lifetime + audit window (`D-019`) | `D-020`, `D-019` |
| `assurance_receipt_ref` | Keyed digest of provider transaction/correlation ID for **idempotency & dispute lookup** (linkable **personal data**) | Provider response ID | `user_id` | Backend eligibility + security audit | Bounded audit TTL (`D-019`); deleted on account removal | Does **not** stop multi-accounting on unlinkable rails (`D-020`, `D-019`) |
| `eligibility_cooldown_until` | Rate-limit retries after `DOES_NOT_MEET_AGE` without permanent ban | Server policy | `user_id` | Backend eligibility guard + self-view | Deleted when expired or account deleted (`D-019`) | Requires `G-05` + `D-019` |
| `review_cases` (`review_case_ref`, `structured_reason_code`, `free_text_note`, `resolved_by`, `resolution_code`, `resolved_at`) | Handle false rejections, timeouts, disputes (`D-018`) | User dispute + support agent | `user_id` + `attempt_id` | User (own case ref/status) + restricted support role | Bounded support TTL (`D-019`) | **Warning:** `free_text_note` **can contain user-entered PII** (never label "non-PII"); prefer `structured_reason_code` and input warnings |
| **Support manual override operation** | Resolve proven technical/provider errors without becoming an **age-assurance bypass** | Restricted support/ops role | `review_case_ref` -> `user_id` | Dual-approved / audited ops only | Immutable audit metadata (`D-018`/`D-019`) | **Must NOT bypass `D-002`:** support cannot mark `ELIGIBLE` on say-so alone; only unlock a fresh retry or act on documented accredited evidence (`D-018`, `G-04`, `G-05`) |
| **Transient external inputs** (PAN/CVV/DOB, DigiLocker XML, OAuth tokens) | External check execution only | User -> Provider | Provider session | External provider only (**Day never logs/stores**) | Subject to provider DPDP/privacy policy | Requires `G-02`/`G-04`/`G-07` before enabling |

---

## 7. Proposed eligibility lifecycle, unknown outcomes, and edge cases (`B02-R6`)

### 7.1 Proposed states (design concepts, not approved API enums)

1. `NOT_EVALUATED`
2. `EVALUATION_IN_PROGRESS`
3. `ELIGIBLE`
4. `UNABLE_TO_DETERMINE`
5. `DOES_NOT_MEET_AGE`
6. `RECHECK_NEEDED`
7. `PROVIDER_UNAVAILABLE_OR_DISPUTED`

### 7.2 Transitions and unknown-outcome reconciliation (`B02-R6`)

| Transition | Actor / Event | Evidence & Reconciliation | Permitted Access | Uncertainty-Aware User Message | Recovery & Unresolved Decision |
| --- | --- | --- | --- | --- | --- |
| `NOT_EVALUATED` -> `EVALUATION_IN_PROGRESS` | Phone-verified user starts check | Server creates `attempt_id` + single-use nonce bound to `user_id`/`sid` | Auth/setup only; no plans/joins | "Checking your 18+ eligibility. Follow the instructions from the check service." | Cancel / return (`D-020`, `B03`) |
| `EVALUATION_IN_PROGRESS` -> `ELIGIBLE` | Valid callback / polled provider result | Valid signature + matching active `attempt_id`/nonce + `over_18=true` | Full MVP access once `declared_age` set | "You're eligible to use Day." (no verified badge) | `D-020`, `D-021` |
| `EVALUATION_IN_PROGRESS` -> `UNABLE_TO_DETERMINE` | Provider returns `not_available` or unsupported rail | Verified inconclusive code | Restricted (no host/join/public profile) | "We couldn't confirm 18+ eligibility with this option." | Retry supported method or open `S-REVIEW` (`D-020`, `D-018`) |
| `EVALUATION_IN_PROGRESS` -> `DOES_NOT_MEET_AGE` | Authoritative `< 18` signal (`ageCheck: "false"`, etc.) | Valid signed negative result | Restricted; public profile hidden | "Day is only available to people 18 and older." | Bounded cooldown (`G-05`) or `S-REVIEW` (`D-018`, `D-019`) |
| `EVALUATION_IN_PROGRESS` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Timeout, 5xx error, user abandonment before callback, or conflicting responses | `attempt_id` marked `UNCERTAIN`; **backend reconciles via status polling / idempotent webhook** before permitting new attempt | Restricted | **"We could not confirm the result. Check the latest status before trying again."** *(Never promise nothing was charged, saved, or processed; if card check used, note any temporary issuer hold depends on card network release.)* | "Check latest status" -> "Try again" / `S-REVIEW` (`D-020`, `G-07`) |
| `ELIGIBLE` -> `RECHECK_NEEDED` | Expiry, issuer notice, or `B03` phone-change / recycled number | Server clock or `B03` security event | New plan/join writes paused; existing history read-only | "Please reconfirm your 18+ eligibility before creating or joining plans." | Re-run approved check (`D-020`, `D-022`) |
| `ELIGIBLE` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Delayed conflicting callback or user dispute | Conflicting webhook or `review_case_ref` opened | New writes paused pending review | "Your eligibility status is under review." | `S-REVIEW` / fresh check (`D-018`, `G-05`) |
| `RECHECK_NEEDED` / `UNABLE_TO_DETERMINE` / `PROVIDER_UNAVAILABLE_OR_DISPUTED` -> `ELIGIBLE` | Asynchronous late success reconciled OR fresh check OR audited support retry | Valid reconciled `over_18=true` for matching `attempt_id` | Full access restored | "Eligibility confirmed. You can continue using Day." | `D-020`, `D-018` |

### 7.3 Unknown outcomes, billing distinction, and edge cases

- **Card holds vs Day billing (`B02-R6`):** If a card-based check is ever approved, distinguish **temporary authorization holds on the user's card** (which depend on the card network/issuer to clear and may appear briefly even after timeout) from **per-verification fees billed by a vendor to Day** (e.g., Stripe Identity bills upon a completed `VerificationReport` of `verified` or `unverified`; ambiguous timeouts require querying the vendor's session/report status API before launching a duplicate chargeable attempt). Do **not** promise automatic provider deletion or instant hold release without provider-specific contractual proof.
- **Conflicting / delayed webhooks:** Process callbacks idempotently keyed by `attempt_id`. If a delayed `ELIGIBLE` callback arrives after timeout while the user remained in `PROVIDER_UNAVAILABLE_OR_DISPUTED` (with no newer attempt), reconciliation transitions cleanly to `ELIGIBLE`. If two callbacks for the same user conflict (`true` vs `false`), hold in `PROVIDER_UNAVAILABLE_OR_DISPUTED` for fresh evaluation/review.
- **Logs, analytics, callbacks:** Never log MSISDNs, `google_sub`, OAuth codes, card tokens, or raw provider payloads; do not assume `free_text_note` in support tickets is PII-free.
- **B03 dependencies:** Sign-out/new-device keeps server `ELIGIBLE` on `user_id`; changing or recycling a mobile number must invalidate MNO-derived eligibility (`RECHECK_NEEDED`) and never auto-merge accounts (`D-022`).

---

## 8. Frontend and accessibility handoff

> Design-time UI inventory only; no Android screens implemented. Any DOB/document upload, selfie capture, or "verified adult" badge is **incompatible with current scope** unless explicitly approved under `G-02`/`G-04`/`G-06`.

| State | Visible data | User actions | Next state | Excluded sensitive data | Policy dependencies |
| --- | --- | --- | --- | --- | --- |
| `S-PRE` | Plain explanation of 18+ requirement, available India method(s), and provider privacy link | "Continue", "Not now / Sign out" | `S-PROG` | No raw tokens, no DOB/selfie prompts | `D-015`, `D-020` |
| `S-PROG` | Non-blocking progress indicator, safe cancel option | "Cancel" | `S-ELIG`, `S-UNABLE`, `S-UNAVAIL`, `S-UNDERAGE` | No callback URLs or session secrets | `D-020` |
| `S-UNAVAIL` | **"We could not confirm the result. Check the latest status before trying again."** + note that external holds/sessions depend on provider status | "Check latest status", "Try again", "Request review" | `S-PROG`, `S-ELIG`, `S-REVIEW` | No stack traces or raw vendor payloads | `D-020`, `G-07` |
| `S-UNABLE` | Neutral explanation that method could not confirm eligibility (distinct from underage) | "Try another option" (if approved), "Request review" | `S-PROG` or `S-REVIEW` | No match scores or internal error codes | `D-020`, `D-018` |
| `S-UNDERAGE` | Plain 18+ notice, cooldown/review info, sign-out/delete option (`D-019`) | "Request review", "Sign out" | `S-REVIEW` or signed out | No permanent ban claim, no fraud score | `G-05`, `D-018`, `D-019` |
| `S-REVIEW` | `review_case_ref`, structured reason selector, explicit warning **not to enter IDs, DOB, or phone numbers** in optional notes | Select reason -> "Submit" | `PROVIDER_UNAVAILABLE_OR_DISPUTED` | No automatic approval promise | `D-018`, `D-019` |
| `S-ELIG` / `S-AGE-EDIT` | Profile preview showing **`Name, Age` only**; integer `Age` field (`18+`) + annual confirmation state (`C1`/`C2`/`C3`) | Save / Confirm age | Discovery / Profile | No verified badge, no photo, no DOB/birth year | `D-021`, `G-06` |
| `S-RECHECK` | Notice explaining reconfirmation needed (expiry or phone change) and paused new writes | "Reconfirm eligibility", "View past plans" | `S-PROG` | No old receipt refs | `D-020`, `D-022` |

**Accessibility:** Plain language, TalkBack live-region announcements on status transitions, `>= 4.5:1` text / `>= 3:1` control contrast, `>= 48dp` touch targets, large-text scaling without clipping, logical focus order, no color-only status encoding, and non-timed recovery screens.

---

## 9. Proposed future acceptance scenarios (not executed tests)

> Future acceptance test matrix for B04/B05/implementation once decisions are approved; **not executed here**.

| ID | Scenario | Expected outcome | Dependencies |
| --- | --- | --- | --- |
| `B02-ACC-01` | Phone-verified user in `NOT_EVALUATED` attempts plan creation/join | Blocked at eligibility guard; directed to `S-PRE`; profile hidden | `D-020`, `D-022`, `B04` |
| `B02-ACC-02` | Client sends forged `eligible=true` or Play `TIER_A` (self-declared) | Server rejects forged claim and treats `TIER_A` as insufficient (`UNABLE_TO_DETERMINE` / gate retained) | `D-020` |
| `B02-ACC-03` | Request times out during `EVALUATION_IN_PROGRESS`; user taps "Check latest status" | UI displays uncertainty-aware message (never "nothing charged/saved"); backend polls/reconciles `attempt_id` before allowing retry | `D-020`, `G-07` |
| `B02-ACC-04` | Delayed callback resolves `attempt_id` after UI timeout | Backend reconciles idempotently to `ELIGIBLE` or `DOES_NOT_MEET_AGE`; conflicting duplicate moves to `PROVIDER_UNAVAILABLE_OR_DISPUTED` | `D-020`, `B05` |
| `B02-ACC-05` | Underage authoritative response despite `declared_age=21` | Enters `DOES_NOT_MEET_AGE`; public profile hidden; cooldown applied; no permanent ban | `D-020`, `G-05`, `D-019` |
| `B02-ACC-06` | Support agent opens `review_case_ref` for disputed result | Agent sees structured reason + status only; cannot arbitrarily flip to `ELIGIBLE` without audited policy criteria | `D-018`, `G-04`, `G-05` |
| `B02-ACC-07` | `age_confirmed_at` passes renewal window and user ignores prompt (`C2`) | Behavior matches approved `C1`/`C2`/`C3` policy (no silent fake birthday increment) | `D-021`, `G-06` |
| `B02-ACC-08` | User eligible under MNO changes verified phone number (`B03`) | Transitions `ELIGIBLE -> RECHECK_NEEDED`; new writes paused until reconfirmed | `D-020`, `D-022` |
| `B02-ACC-09` | Eligible user views peer profile | Sees `display_name` and integer `declared_age` only; no badge, DOB, phone, or `assurance_receipt_ref` | `D-021`, `G-06`, `B04` |
| `B02-ACC-10` | TalkBack user navigates `S-UNAVAIL` -> "Check latest status" -> `S-REVIEW` | Clear spoken state announcements, `>=48dp` controls, non-timed recovery, PII warning read aloud | `D-020`, `D-018` |

---

## 10. Explicit human decision table

| Decision ID & Question | Recommended choice & alternatives | Data / privacy / access / cost consequences | Conflicting or changed requirement | Work unblocked by approval | Work that remains blocked |
| --- | --- | --- | --- | --- | --- |
| **`D-015` India Launch Scope:** Formally confirm **India** as MVP launch market? | **Recommended:** Confirm India as initial MVP launch region (matching user direction).<br>**Alt:** Multi-region/global (blocks single regional rail). | Scopes legal/vendor evaluation to DigiLocker/API Setu, Airtel/Jio/Vi Open Gateway, RBI payment rules, and Indian catalogs. | None (`D-015` formalizes user's stated India context). | Unblocks India-specific vendor quoting (`D-020`) and catalog sourcing (`D-015`). | Vendor contracts/spend (`G-07`), deployment (`G-10`). |
| **`D-020` India Assurance Method (`G-04`, `G-07`):** Which rail is authorized for commercial/API quoting and residual-risk acceptance? | **Recommended:** Investigate/quote **1A (DigiLocker/DPDP virtual-token attribute-only `over_18`)** or **1B (Indian MNO CAMARA `kyc-age-verification`)**.<br>**Alts:** **H1** (processor-hosted DigiLocker/PAN transient DOB parsing); **H2** (primary credit card + high exclusion); **H3** (revisit `D-002`/`D-005`). | **1A/1B:** Zero Day DOB/ID collection; relies on historical UIDAI/telco KYC; 1B carries family-SIM risk; **commercial quotes unknown (`G-07`)**.<br>**H1:** Transmits DOB/ID/photo at processor (`G-02`/`D-005` check).<br>**H2:** Excludes debit-only/unbanked young adults; Yoti card flow collects DOB (`G-02`). | **1A/1B** preserve `D-002`/`D-005` at Day.<br>**H1/H2** require `G-02` (and `D-005` check for Aadhaar photo).<br>**H3** requires `G-01`/`G-02`. | Unblocks formal vendor inquiry/architecture for `B04`/`B05` once API availability & quotes return. | Live provider integration, SDKs, and spend until vendor/cost approved under `G-07`; `B03` (`D-022`). |
| **`D-021` Public Age & Confirmation (`G-02`, `G-06`):** Approve `P1` and select missed-confirmation rule (`C1`/`C2`/`C3`) + upper bound? | **Recommended:** `P1` (self-declared integer `>= 18`, configurable upper sanity bound e.g. 120, no verified badge) + **`C2`** (hide from discovery after missed annual confirmation).<br>**Alts:** `C1` (soft prompt—unbounded drift), `C3` (pause writes), `P2` (store private DOB). | `P1`+`C2`: zero DOB stored; prevents indefinite stale public age without banning account.<br>`P2`: exact birthdays, adds sensitive DOB column. | `P1` preserves `D-003`/`D-005`; `C2`/`C3` need `G-06`/`G-05` confirmation; `P2` needs `G-02`. | Unblocks `B04`/`B05` public-profile age semantics (with `D-020`/`D-022`). | Full `B04`/`B05` identity contracts remain blocked on `D-020` & `B03`. |
| **`D-018` / `D-019` / `G-05` Lifecycle, Support & Retention:** Approve cooldown, non-bypassable support overrides, and TTLs? | **Recommended:** Bounded cooldown (no permanent ban), structured-reason support cases with PII input warnings and audited retry-unlock-only overrides, short attempt/receipt TTLs. | Prevents undocumented support bypasses and indefinite retention of linkable attempt/receipt IDs. | None (Deferred `D-018`/`D-019`; gated `G-05`). | Unblocks `B04`/`B05` support/cleanup endpoint & table design. | Production ops & release before public launch. |

---

## 11. Research sources, access limitations, and Cloud finding closure

### 11.1 Primary sources inspected on 2026-11-26

| Source & Exact URL | Version / Date | Facts verified | Limitations / Status |
| --- | --- | --- | --- |
| Android Developers — Play Age Signals Overview, Use, Request, Responses, Release Notes (`https://developer.android.com/google/play/age-signals/overview`, `.../use-age-signals-api`, `.../request-age-signals`, `.../understand-age-signals-responses`, `.../release-notes`) | Library `0.0.6` (Nov 2026); docs updated `2026-11-18` / `2026-11-19` UTC; Terms Oct 2025 | `getApplicableAgeFeatures()` (`MANDATORY_SHARING`), `requestAgeSignalsAccess()`, `checkAgeSignals()`, `userStatus` removed in `0.0.4`, free API, ToS profiling/analytics ban | Vendor docs (`HTTP 200`); `MANDATORY_SHARING` applies only in statutory jurisdictions |
| Android Developers API Ref (`.../reference/com/google/android/play/agesignals/AgeSignalsResult`, `.../model/AgeRangeSource`, `.../model/AgeSignalsStatus`, `.../model/ApplicableAgeFeature`) | Updated `2026-11-18` UTC | Exact fields (`ageLower`, `ageUpper`, `ageRangeSource` `TIER_A`–`TIER_D`, `significantChangeStatus`, `significantChangeApprovalDate`, `installId`) | Vendor API ref (`HTTP 200`) |
| Google Account Help (`https://support.google.com/accounts/answer/1333913?hl=en`) | Accessed `2026-11-26` | Flagged-account verification (ID, card, region-dependent selfie; 14-day grace / 30-day deletion) | `HTTP 200`; governs flagged Google accounts, does not guarantee Play `TIER_C`/`TIER_D` |
| CAMARA `KnowYourCustomerAgeVerification` (`https://github.com/camaraproject/KnowYourCustomerAgeVerification/blob/r2.3/code/API_definitions/kyc-age-verification.yaml` & `README.md` at `r2.3`) | Release `r2.3` (`2026-11-20`), API `v0.3.0`, commit `d13c01c038816d1097e58f87655a3be939974070` | **Sandbox API**; contract-holder semantics; string `"true"`/`"false"`/`"not_available"`; 2-legged requires `phoneNumber`, 3-legged forbids `phoneNumber` | Spec only (`HTTP 200`); does not establish Indian carrier production availability or pricing |
| EU AV Blueprint (`https://github.com/eu-digital-identity-wallet/av-doc-technical-specification/blob/v1.0.6/docs/architecture-and-technical-specifications.md`, `.../annex-A-av-profile.md`, and `main` commit `8b9728752bd8d8eede6077ade4be8900949de2d9`) | Tag `v1.0.6` (`febecb89`); `main` `8b97287` (`2026-09-02`) | OpenID4VCI/VP + ISO mDoc batch (30) + `v1.0.6` experimental ZKP vs `main` Sec 7 ZKP; Annex A exclusions; `ageverification.dev` timed out (`HTTP 000`) | EU eIDAS scope only; inapplicable in India |
| Reserve Bank of India Circular `RBI/2025-26/26 DOR.MCS.REC.17/01.01.003/2025-26` (`https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12835&Mode=0`) | `2025-04-21` | Minors aged 10+ may independently open/operate deposit accounts; fresh KYC at 18 | `HTTP 200`; establishes Indian bank/UPI ownership does not prove 18+ |
| API Setu Partner Portal & Blog (`https://partners.apisetu.gov.in/`, `https://blog.apisetu.gov.in/kyc-benefits-with-apisetu-gateway/`) | Accessed `2026-11-26` | OAuth 2.0 partner onboarding for DigiLocker document pulls (Aadhaar/PAN contain DOB/name/photo) | `HTTP 200`; attribute-only virtual-token API schema unverified; MeitY DPDP Rules PDF URL returned `HTTP 404` |
| GSMA India Open Gateway Press Release (`https://www.gsma.com/newsroom/press-release/indian-mobile-operators-help-online-businesses-combat-scams-and-identity-theft-through-new-federated-network-services-supported-by-gsma-open-gateway/`) | Accessed via search `2026-11-26` | Airtel, Jio, Vi federated Number Verification & SIM Swap | Returned `HTTP 403` to automated `curl`; commercial `kyc-age-verification` launch in India unverified |
| UK Ofcom Statement (`https://www.ofcom.org.uk/online-safety/protecting-children/statement-age-assurance-and-childrens-access`) & UK ICO News (`https://ico.org.uk/about-the-ico/media-centre/news-and-blogs/2024/01/ico-publishes-updated-commissioner-s-opinion-on-age-assurance-for-the-children-s-code/`) | Ofcom Jan/Apr 2025 (PDFs Oct 2026); ICO Jan 2024 | UK regulatory benchmark (non-biometric HEAA criteria; data minimization). ICO subpage returned `HTTP 405` to `curl` | UK law benchmark only—not Indian law |
| Stripe Identity Docs (`https://docs.stripe.com/identity`, `.../verification-checks`) & Yoti Developer Docs (`https://developers.yoti.com/age-verification/credit-card`, `.../mobile`) | Accessed `2026-11-26` | Stripe check types (`HTTP 200`); Yoti card check collects name, DOB, postcode, PAN, CVV + temporary hold | Stripe static HTML did not render USD flat pricing (`G-07` quote needed for India); Yoti docs are client-side SPA (`20826` bytes static HTML) and B2B pricing is unpublished |

### 11.2 Codex Cloud finding closure table

| Finding ID | Correction made | Section & primary-source evidence | Remaining uncertainty / human decision |
| --- | --- | --- | --- |
| **`B02-R1`** | Removed assumed global scope, zero-spend rule, and blanket ban on historical upstream KYC; separated Day-side, provider-side, historical KYC, and local device layers; separated technical feasibility, India readiness, policy, and spend. | Sections 1.1, 3.1, 10 (`D-015`, `D-020`, `G-02`, `G-04`, `G-07`) | Formal `D-015` confirmation of India release; `G-04` acceptance of historical KYC. |
| **`B02-R2`** | Defined explicit assurance target before methods; analyzed weakest-link fallback degradation; replaced unvetted cascade with smallest defensible India MVP (`1A` / `1B` + explicit unsupported-user policy / `H1`–`H3` choices). | Sections 1.2, 1.3, 3.2, 10; RBI `2025-26/26`, CAMARA `r2.3`, API Setu | Live commercial availability of India 1A virtual tokens or 1B MNO `kyc-age-verification`; `D-020` choice. |
| **`B02-R3`** | Corrected Google Play Age Signals to `0.0.6` (`ageRangeSource` `TIER_A`–`TIER_D`, `getApplicableAgeFeatures()`, `requestAgeSignalsAccess()`, `checkAgeSignals()`, ToS limits) and CAMARA to `r2.3`/`v0.3.0` (Sandbox, contract-holder, string enums, 2-leg vs 3-leg `phoneNumber` rules). | Section 3.2; Android Developers (`2026-11-18`/`19`), CAMARA `r2.3` (`d13c01c0`) | Indian carrier production rollout of CAMARA `r2.3` unverified. |
| **`B02-R4`** | Separated EU AV Blueprint (`v1.0.6` vs `main` `8b97287`) from generic OpenID4VP/wallets; compared replay, session binding, human confidence, and multi-account unlinkability; removed false nonce/dedup guarantees; marked linkable receipts personal data. | Sections 3.2, 4, 6; EU AV Blueprint `v1.0.6` & `8b97287` | `D-022` (`B03`) owns cross-account phone uniqueness. |
| **`B02-R5`** | Removed 364-day bound; noted optional reminders can be ignored indefinitely; added explicit missed-confirmation treatments (`C1`/`C2`/`C3`); qualified `120` as a configurable sanity bound awaiting `D-021`. | Sections 5, 8, 10 | Human selection of `C1` vs `C2` vs `C3` (or `P2` DOB) under `D-021`/`G-06`. |
| **`B02-R6`** | Removed all "nothing charged/saved/processed" promises; standardized uncertainty-aware messaging; added asynchronous reconciliation, delayed/conflicting callback rules, and card-hold vs Day-billing distinction. | Sections 7, 8, 9 | Provider-specific reconciliation & billing terms under `G-07`. |
| **`B02-R7`** | Inventoried all data and operations (`eligibility_attempts`, nonces, receipts, cooldowns, `review_cases`, free-text PII warning, non-bypassable support overrides, age-confirmation metadata, transient external data). | Section 6 | Retention TTLs (`D-019`), cooldowns (`G-05`), and support workflows (`D-018`). |
| **`B02-R8`** | Audited every URL directly (`HTTP 200` vs `403`/`404`/`405`/`000`), pinned repo tags/commits, verified Yoti card-check inputs/hold, removed unverified Stripe flat pricing claims, distinguished UK Ofcom/ICO benchmarks from Indian law. | Sections 3.2, 11.1 | Inaccessible/SPA/geo-routed pages (`ageverification.dev`, MeitY PDF, GSMA `403`, ICO `405`, Yoti SPA, Stripe pricing) documented honestly. |
