# B02 — Eligibility (18+) and Public-Age Design Proposal

> **Status: Proposed; awaiting human decisions.** Prepared under `AP-020` on 2026-11-26, incorporating human confirmation of **India** as the initial MVP launch region (`AP-021`, `D-015` region scope only) and resolving Codex Cloud findings `B02-R1`–`B02-R8` and `B02-N1`–`B02-N6`. This packet selects no assurance vendor, authorizes no personal-data collection, spending, or restrictions, and makes no implementation, schema, or OpenAPI changes. `D-020` and `D-021` remain **Blocked**.

## 1. Executive recommendation and assurance target

### 1.1 Premise, processing layers, and India launch scope

On 2026-11-26, the human confirmed **India** as Day's initial MVP launch region (`AP-021`, `D-015` region scope only; movie/theatre/showtime catalog sourcing remains Deferred, and no assurance method, collection, restriction, spending, or implementation is approved). Evaluating adulthood assurance requires separating four distinct processing layers:

1. **Data collected or processed by Day:** Only approved account attributes (`display_name`, `google_sub`, verified mobile number under `D-003`/`D-004`) plus any proposed eligibility metadata; no DOB, ID documents, photos, or biometrics without `G-02`/`G-04`.
2. **New processing initiated at an external provider:** Inputs transmitted by the user or Day to a third-party processor during verification (for example, card PAN/CVV/DOB, OAuth consent, or document images).
3. **Existing historical records at an issuer, bank, or operator:** Historical KYC already completed when a user opened a bank account, mobile subscription, or national eID. Existing issuer records do not automatically violate Day's collection rules if Day triggers no forbidden collection and receives no prohibited attributes, though their accuracy, binding, and compliance require review (`G-04`).
4. **Local device authentication:** OS-level screen lock or biometric unlock inside a third-party wallet or banking app stays on the user's device and is distinct from Day collecting or performing biometric onboarding (`D-005` bars Day from biometric onboarding, face recognition, or selfie verification).

Day does **not** require global coverage in MVP, zero eventual vendor spend (paid services are **gated** by `G-07`, not permanently barred), or a blanket ban on external issuers having historical KYC.

### 1.2 Proposed assurance target (before evaluating or selecting methods)

Before choosing any mechanism, Day must define what `18+` assurance must establish under `D-002`/`D-005`:

- **Target threshold:** Establish with higher confidence than self-declaration, Google login, or SMS OTP (`D-002`, `D-004`) that the **Day applicant** is an adult aged **18+**, while preserving Day's ban on selfies/facial biometrics (`D-005`) and minimizing personal data at Day (`G-02`).
- **Evidence-to-applicant binding:** Remote non-biometric checks face an inherent gap between *control of an account/SIM/card/session* and *the physical person operating Day*. Acceptable residual risk (for example, family-shared devices/SIMs vs casual minor self-signup) requires an explicit human policy standard under `G-04`.
- **No invented error metrics:** No false-acceptance or false-rejection percentages are claimed here because no live trials have been run and no India-specific audited error benchmarks were observed.
- **Weakest-link rule:** Offering a multi-method fallback lowers effective assurance to the **weakest accepted rail** if an ineligible user can freely select the weaker option.
- **Unsupported users & accessibility:** Any financial, telco, or digital-locker rail can exclude legitimate Indian adults (qualitative exclusion risk for adults lacking a credit card, an individual-name SIM, or DigiLocker access). Any future chosen method must be paired with an explicit unsupported-user policy approved under `G-04`/`D-018`.

### 1.3 Recommendation: Defer method selection pending bounded India research (`B02-N2`)

**Day should NOT select or activate any adulthood-assurance method yet.** Current verified evidence is insufficient to recommend any India method for `D-020` approval without further bounded research and a human assurance-standard decision (`G-04`):

- **Why existing researched rails do not settle `D-020` for India today:**
  - **EU Age Verification Blueprint** (`eu-digital-identity-wallet`) relies on EU eIDAS Trusted Lists and Member State Attestation Providers—inapplicable in India.
  - **Google Play Age Signals API (`0.0.6`)** does not return `MANDATORY_SHARING` or mandatory `TIER_C`/`TIER_D` signals in India today; outside mandatory-sharing jurisdictions, returned `TIER_A` or `NOT_SHARED` signals do not establish verifiable 18+ assurance for Day (Section 3.2).
  - **Indian deposit accounts & UPI** do not prove 18+ (RBI permits minors aged `10+` to conditionally operate deposit accounts, and NPCI UPI Circle supports delegated minor payments; Section 3.2).
  - **Credit cards** vary by issuer for add-on cards (ICICI Bank Plus Add-on Cards allow ages `12+`), possession does not bind the applicant to an adult primary cardholder, concrete providers such as Yoti collect DOB (`G-02`), and requiring a credit card creates qualitative exclusion risks.
  - **Research candidates (`1A` and `1B`) are NOT assurance recommendations:**
    - *Research candidate `1A` (DPDP Rule 10 / DigiLocker attribute-only inquiry):* India's DPDP Rules, 2025 (`G.S.R. 846(E)`, published 2025-11-13) Rule 10 governs **verifiable parental consent for processing a child's data** (commencing **2027-05-13** under Rule 1), not a general adult-verification service. Whether DigiLocker / API Setu offers any commercial attribute-only `over_18` virtual-token endpoint (without exposing Aadhaar XML DOB, gender, and photo) is **unverified**.
    - *Research candidate `1B` (Indian MNO CAMARA `kyc-age-verification` `r2.3` inquiry):* `kyc-age-verification` (`r2.3` / `v0.3.0`) is a Sandbox specification whose live commercial rollout and tariffs on Indian carriers (Airtel, Jio, Vi) are **unverified**—and crucially, a CAMARA result checks only the **subscription contract holder**, leaving an unresolved applicant-binding gap (Section 3.2).
- **Next bounded actions (no spend, no PII collection):**
  1. Authorize bounded, zero-spend technical/documentation verification (`D-020` research step) on (a) whether API Setu / DigiLocker exposes any privacy-minimized `over_18` assertion for private relying parties without DOB/photo/gender, and (b) whether Indian operators offer production `kyc-age-verification` with pricing and any binding guarantees.
  2. Obtain a human `G-04` standard decision on **applicant-binding tolerance** and **collection boundaries**: specifically, whether non-binding contract-holder checks are disqualified outright, whether processor-transient document/DOB checks (`G-02`) are open for evaluation if `1A` does not exist, or whether `D-002`/`D-005` should be revisited (`G-01`/`G-02`).

---

## 2. Requirements and decision traceability

| Requirement / Gate | Source | Impact on B02 Design |
| --- | --- | --- |
| Minimum age 18+; self-declared age, Google, OTP do not prove adulthood | [decision-register.md](../../governance/decision-register.md) `D-002`, `D-004`; [requirements.md](../requirements.md) `ID-01`, `ID-03`, `ID-04` | Disqualifies self-declaration, T&Cs, Google-only, and SMS OTP as 18+ assurance. |
| Public profile attributes are name and age only; no photo | `D-003`, `PF-01`, `S-004` | Preserves integer `age` alongside `display_name`; bars age bands, birth year, photos, and verification badges unless `G-06` approves a change. |
| Phone numbers, Google subjects, sessions, verification details stay private | `D-003`, `D-004`, `G-06`; [privacy-and-security.md](../../security/privacy-and-security.md) | Assurance state, method refs, attempts, receipts, cooldowns, and review cases stay private and never leak into public endpoints or logs. |
| No face recognition/verification, biometrics, photos, gender inference; no DOB/documents/extra PII without gate | `D-005`, `G-02`, `G-03` | Bars Day-initiated facial age estimation and selfie matching (`D-005`). Any processor-side DOB/document/ID-number collection triggers `G-02`/`G-04`. |
| India confirmed as initial MVP launch region (`AP-021`) | [approval-gates.md](../../governance/approval-gates.md) `AP-021`; `D-015` | Scopes evaluation to India; catalog source/licensing (`D-015` catalog part) remains Deferred. Grants no method/spend/implementation authority. |
| Moderation/appeals, retention/deletion, paid services gated | `D-018`, `D-019`, `G-04`, `G-05`, `G-07` | All cooldowns, review operations, retention windows, and vendor spending remain **Proposed** only. |
| Google + mandatory mobile OTP; linking/recovery/provider unresolved | `D-004`, `D-022`, `D-023` | B03 owns auth sequencing, linking, recovery, and recycled-number handling; B02 defines eligibility-coupling points only. |
| Frozen historical specs non-implementation-ready | [openapi.yaml](../../api/openapi.yaml), [database-design.md](../../data/database-design.md), [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [ADR 0007](../../adr/0007-private-coordination-and-minimal-data.md) | B02 makes no wire-schema or SQL edits; B04/B05 consume approved B02/B03 decisions later. |

---

## 3. Alternatives and evidence comparison

### 3.1 Candidate comparison across processing layers

| Candidate | Day-side data | New external provider processing | Historical issuer/operator records | Local device auth | Status & India applicability | Disposition |
| --- | --- | --- | --- | --- | --- | --- |
| **B1. Self-declaration** | Claimed age / checkbox | None | None | None | Global | **Fails `D-002`/`ID-04`** (baseline only) |
| **B2. Google Sign-In + SMS OTP** | Google `sub`, phone | OIDC + SMS delivery | Google account / SIM | Optional Google prompt | Global | **Fails `D-002`/`D-004`** (baseline only) |
| **A. Google Play Age Signals API (`0.0.6`)** | `ageRangeSource`, `ageLower`/`ageUpper`, `installId`, `significantChange*` | Google Play runtime check | Google account, Family Link, Play billing/ID/selfie (if verified) | Device Google account | Beta vendor API; India has no mandatory-sharing mandate | **Does not establish sufficient 18+ assurance for Day** (Section 3.2) |
| **B. EU AV Blueprint (`v1.0.6` / `8b97287`) & EUDI Wallet** | ZKP or ISO mDoc `age_over_18` + `session_transcript` | None at presentation | EU national eID / passport / bank / SIM at EU AP | AVI PIN / local biometric unlock | EU eIDAS specification; **inapplicable in India** | **Not viable for India** |
| **C. CAMARA `kyc-age-verification` (`r2.3` / `v0.3.0`) [Research candidate `1B`]** | 3-leg OAuth token or 2-leg `phoneNumber` + `ageThreshold: 18` | MNO / aggregator API lookup | Telco SIM-KYC (ID/credit check) | Subscriber OAuth/CIBA consent | **Sandbox spec**; Indian carrier deployment & pricing **unverified** | **Unverified research candidate only**; fails applicant-binding (Section 3.2) |
| **D. DigiLocker / API Setu (India) [Research candidate `1A`]** | OAuth token + consent scope | API Setu / DigiLocker redirect | UIDAI Aadhaar / Income Tax PAN / MoRTH DL | DigiLocker OTP / PIN | Standard doc pulls exist; attribute-only `over_18` API **unverified** | Standard doc pulls expose DOB/gender/photo (**`G-02`/`D-005` conflict**); `1A` attribute-only check unverified |
| **E. Indian Deposit Accounts & NPCI UPI Circle** | Payment/bank token | Bank/NPCI redirect | Bank KYC / primary-user delegation | Bank/UPI app PIN or device lock | Deployed in India (`RBI/2025-26/26`, `NPCI OC201`) | **Fails `D-002`/`ID-04`**: minors `10+` can operate deposits; minors can use UPI Circle |
| **F. Credit Card Auth (e.g., Yoti credit-card example)** | Tokenized pass/fail + receipt ref | **Yoti example:** name, DOB, postcode, PAN, CVV + temporary hold | Issuer KYC (ICICI Plus Add-on allows `12+`; HDFC/SBI add-on `18+`) | 3DS / OTP | Deployed globally; issuer rules vary; qualitative exclusion risks | **Not recommended now**: ICICI `12+` add-on gap, weak applicant binding, processor DOB (`G-02`), `G-07` cost |
| **G. Database / ID-Number Lookup (e.g., Stripe ID Number)** | Name, DOB, ID/SSN forwarded to vendor | Vendor DB / bureau lookup | Credit bureau / gov registry | None | Stripe ID-number lookup is **US SSN only** | **Conflicts with `D-005`/`G-02`** (collects DOB + national ID) |
| **H. Doc-Only vs Doc+Selfie / Facial Estimation (Stripe / Yoti)** | Session ID / pass-fail | Gov ID scan (+ live selfie for biometric modes) | Gov issuer | Camera capture | Deployed globally | **Biometric modes barred by `D-005`**; doc-only conflicts with `G-02` and lacks holder binding |

### 3.2 Primary-source evaluation of key mechanisms

#### India DPDP Act 2023 & DPDP Rules, 2025 (`B02-N1`)
- **Exact Gazette & commencement evidence:** MeitY notified the **Digital Personal Data Protection Rules, 2025** via Gazette Notification **`G.S.R. 846(E)`** on **13 November 2025** (under the Digital Personal Data Protection Act, 2023). Under **Rule 1 (Short title and commencement)**, only Rules 1, 2, and 17–21 commenced on 13 November 2025; Rule 4 commences after 12 months (13 November 2026); **Rules 3, 5–16 (including Rule 10), 22, and 23 commence 18 months from publication (13 May 2027)**.
- **Subject and scope of Rule 10:** Rule 10 is titled **"Verifiable consent for processing of personal data of child"** (implementing Section 9 of the DPDP Act, 2023). It requires a Data Fiduciary to apply due diligence before processing a child's (under-18) personal data to verify that the person granting consent is an identifiable adult parent/guardian—referencing reliable fiduciary-held details or voluntarily provided identity/age details or a **virtual token** mapped to such details made available and verified by an **"authorised entity"**, including a **Digital Locker service provider**.
- **What Rule 10 does NOT establish:** Rule 10 is **not** in force until 13 May 2027, does **not** create a general 18+ adult-user age-verification mandate or service for all platforms, and does **not** prove that a public or commercial DigiLocker `over_18` virtual-token API exists today. Any inquiry into whether API Setu / DigiLocker exposes an attribute-only `over_18` token for private relying parties (versus standard OAuth document pulls via `https://partners.apisetu.gov.in/` returning Aadhaar XML/PAN with exact `dob`, `name`, `gender`, and Base64 `Pht` photo) is a separate **unverified technical/commercial exploration (`Research candidate 1A`)**.

#### CAMARA `kyc-age-verification` (`r2.3` / `v0.3.0`) (`B02-N2`, `B02-N6`)
- **Pinned specification:** Release **`r2.3`** (published `2026-11-20`, commit `d13c01c038816d1097e58f87655a3be939974070`, API version `0.3.0`, **Sandbox API Repository**): `https://github.com/camaraproject/KnowYourCustomerAgeVerification/blob/r2.3/code/API_definitions/kyc-age-verification.yaml` and `https://github.com/camaraproject/KnowYourCustomerAgeVerification/blob/r2.3/README.md`.
- **Contract-holder & result semantics (`POST /verify`, `VerifyRequestBody`, `VerifyResponseBody`, `Note3`):**
  - Checks whether the **contract holder of the subscription** has `age >= ageThreshold` (`integer 0..120`, subject to narrower local regulatory limits returning `400 OUT_OF_RANGE`).
  - `ageCheck` is a **string enum** `"true"` | `"false"` | `"not_available"` (not a JSON boolean). Optional properties: `verifiedStatus` (`boolean`), `identityMatchScore` (`integer 0..100`), `contentLock` (`"true"`|` "false"`|` "not_available"`), `parentalControl` (`"true"`|` "false"`|` "not_available"`). When `ageCheck == "not_available"`, `verifiedStatus` and `identityMatchScore` are omitted (`Note2`).
  - **Authorization & `phoneNumber` rules (`Identifying the phone number from the access token`):** **2-legged** tokens (only where agreed) **MUST** include E.164 `phoneNumber` (`422 MISSING_IDENTIFIER` if omitted); **3-legged** tokens (mandatory per spec where personal data and user opt-in/opt-out apply) derive the phone number from the token and **MUST NOT** include `phoneNumber` (`422 UNNECESSARY_IDENTIFIER` even if matching). Optional identity fields (`idDocument`, `name`, `birthdate`, `email`, etc.) affect `identityMatchScore` only and do **not** change the contract-holder subject (`Note3`); Day must not send unapproved identity fields (`D-005`/`G-02`).
- **Critical applicant-binding limitations (`B02-N2`):**
  - **Positive result (`ageCheck == "true"`) does NOT establish that the Day applicant is an adult:** A minor using a parent-, sibling-, or employer-registered mobile subscription produces `ageCheck == "true"`.
  - **Negative result (`ageCheck == "false"`) does NOT establish that the Day applicant is underage:** An adult using a line whose contract holder is registered differently or misclassified produces `ageCheck == "false"`.
  - **Consent and mobile OTP do NOT close this gap:** 3-legged subscriber consent and Day's SMS OTP prove possession/control of the SIM at login time, not that the SIM user is the legal contract holder.
- **Specification vs Indian deployment:** GSMA's India announcement (`gsma.com`, Airtel/Jio/Vi) highlights federated **Number Verification** and **SIM Swap** APIs (`HTTP 403` to automated `curl`; verified via search). Commercial availability, `not_available` rates, and pricing of CAMARA `kyc-age-verification` in India are **unverified** (`Research candidate 1B` only).

#### Google Play Age Signals API (`com.google.android.play:age-signals:0.0.6`) (`B02-N4`, `B02-N6`)
- **Exact current workflow (`0.0.6`, Nov 2026):** `userStatus` was deprecated and removed in `0.0.4` (July 2026). Current docs (`overview`, `request-age-signals`, `understand-age-signals-responses`, `release-notes`, and API references `AgeSignalsResult`, `AgeRangeSource`, `AgeSignalsStatus`, `ApplicableAgeFeature`) specify:
  1. Optional `getApplicableAgeFeatures()` -> `ApplicableAgeFeaturesResult.features()` contains `ApplicableAgeFeature.MANDATORY_SHARING` (`1`) only in regions with laws requiring app-store age sharing; returns empty set `[]` elsewhere.
  2. `requestAgeSignalsAccess(Activity)` -> `AgeSignalsAccessResult.ageSignalsStatus()` returns `SHARED` (`1`), `NOT_SHARED` (`2`), or `VERIFICATION_REQUIRED` (`3`). In mandatory US states, no in-app consent prompt appears (`SHARED` if verified/supervised, `VERIFICATION_REQUIRED` if user must verify in Play Store). Elsewhere, sharing depends on user/parent settings (`Ask before sharing`, `Always Share`, `Never Share`, or Family Link settings).
  3. Only when `SHARED` does `checkAgeSignals()` return `AgeSignalsResult`: `ageLower()`, `ageUpper()`, `ageRangeSource()`, `significantChangeStatus()`, `significantChangeApprovalDate()`, `installId()`.
- **Provenance tiers & official response examples (`understand-age-signals-responses`, `Example 1`–`Example 6`):**
  - `AgeRangeSource` defines `UNSPECIFIED (0)`, `TIER_A (1)` (*"User has provided their age information to Google. Google may or may not have confirmed this information"*), `TIER_B (2)` (*"Supervised user (i.e. the guardian attests to the user's age range)"*), `TIER_C (3)` (*"assessed by using credit card, email address, selfie assessment, Government ID, or Tax ID"* — returned **only** in regulated mandatory-verification regions such as US-TX), and `TIER_D (4)` (*"checked by using a combination of Government ID and selfie assessment, or Digital ID"* — returned **only** in regulated mandatory-verification regions).
  - **Crucial nuance (`B02-N4`):** Official **`Example 1`** and **`Example 2`** prove that **even when an adult user has verified their age with Digital ID, selfie, credit card, or Tax ID**, if they are in a region without mandatory sharing and choose to share their age, Play returns empty `features ({})` and **`AgeRangeSource.TIER_A`** (`ageLower=18, ageUpper=null`)! Conversely, for a **supervised user** whose guardian shares (`Example 4` & `Example 6`), Play returns **`AgeRangeSource.TIER_B`** with `ageLower`/`ageUpper` (for example, `13..15`), `significantChangeStatus`, `significantChangeApprovalDate`, and `installId`; if the user/parent declines sharing (`Example 5`), all fields return `null` (`NOT_SHARED`).
  - Therefore, Day must **not** infer "Google only has self-declared data" from the absence of `MANDATORY_SHARING`. Instead, the defensible conservative rule is **whether the returned Play signal establishes sufficient assurance for Day**: because `TIER_A` covers both confirmed and unconfirmed user-provided ages (`Example 1`–`3`) and `NOT_SHARED` returns `null` (`Example 5`), the returned Play signal outside mandatory jurisdictions does **not** establish verifiable 18+ assurance for Day (and `TIER_C`/`TIER_D` where returned in mandatory US states may rely on selfie/ID). Terms of service (Oct 2025) also bar using the API for advertising, marketing, profiling, or analytics.

#### Indian Financial & Payment Instruments (`B02-N5`, `B02-N6`)
1. **Bank deposit ownership vs conditional minor operation (`RBI/2025-26/26 DOR.MCS.REC.17/01.01.003/2025-26`, 21 April 2025, Para 2):**
   - *Deposit ownership:* Minors of **any age** may hold savings/term deposit accounts operated through a natural/legal guardian (including mother).
   - *Conditional independent operation:* Minors above an age limit **not less than 10 years** (subject to individual bank risk-management policy and amount/term limits) may open and independently operate savings/term deposit accounts and receive **ATM/debit cards**, internet banking, and cheque books (no overdraft allowed; fresh operating instructions, specimen signature, and balance confirmation required upon attaining age 18). Thus neither bank-account ownership nor debit-card/netbanking control establishes age `18+`.
2. **Delegated UPI payments (`NPCI/UPI/2024-25/OC201` & UPI Consolidated Circular):**
   - NPCI **UPI Circle** enables a primary bank account holder to delegate UPI payments to up to 5 secondary users—explicitly including **children/minors**—under **Full Delegation** (up to `₹15,000`/month and `₹5,000`/transaction, subject to OVD/KYC recording by the PSP/bank) or **Partial Delegation** (secondary user initiates, primary user authorizes each transaction with UPI PIN). Therefore, possessing or transacting with a UPI handle does **not** establish age `18+`.
3. **Primary credit cards vs add-on/supplementary cards & issuer-specific rules:**
   - Under RBI's **Master Direction – Credit Card and Debit Card – Issuance and Conduct Directions, 2022** (amended `RBI/2023-24/132`, 7 March 2024), an add-on card is a supplementary card issued within the credit limit and liability of the primary cardholder.
   - Issuer-specific age rules vary across Indian banks:
     - **HDFC Bank Add-on Card** (`https://www.hdfc.bank.in/credit-cards/add-on-card`): `Age Criteria: 18 to 80 years` for eligible family add-on members.
     - **SBI Card Add-on Card FAQs** (`https://www.sbicard.com/en/faq/add-on-card.page`): `above 18 years` for eligible family add-on members (using add-on applicant Aadhaar + DigiLocker KYC).
     - **ICICI Bank Credit Card FAQs** (`https://www.icici.bank.in/personal-banking/cards/credit-card/faqs`): primary applicants *"must generally be 18 years or older"*, whereas **Plus (Add-On) Cards** can be issued to **`children 12 years and above`**!
   - **Possession vs binding:** Validating a card PAN/CVV/OTP confirms control of that card instrument/OTP at that moment—**not** that the Day applicant is an adult primary holder (an ICICI Plus Add-On cardholder may be `12–17`, and a minor may enter a borrowed family card).
   - **Concrete card-check example — Yoti Credit Card Check** (`https://developers.yoti.com/age-verification/credit-card`): Per search summaries of Yoti's documentation, Yoti asks users for **name, date of birth, postcode, PAN, and CVV**, places a **temporary authorization hold** (e.g., `30p` in UK examples), and cancels the hold upon completion (while returning only a pass/fail token to the relying party). *Limitations:* `developers.yoti.com` served only an SPA HTML shell (`20826` bytes) to automated `curl`, so exact field/hold rules cannot be assumed to apply identically to other card processors, and Yoti's B2B pricing is unpublished. Credit-card-only gating also introduces **qualitative exclusion risks** for Indian adults without a credit card (no population percentage is assumed without an audited Indian survey).
4. **Stripe Identity (`https://docs.stripe.com/identity`, `https://docs.stripe.com/identity/verification-checks`):** Confirms Document checks, Selfie checks (biometric face matching—barred by `D-005`), and ID Number checks (US SSN + Name + DOB—US-only and barred by `G-02`). Static HTML fetched from `https://stripe.com/identity` and `https://stripe.com/us/pricing` did not render flat USD per-check numbers from this host IP; commercial pricing in India is **unknown (`G-07` quote required)**.

#### EU AV Blueprint (`v1.0.6` & `8b97287`) and UK Regulatory Benchmarks (`B02-N6`)
- **EU AV Blueprint:** Tagged release **`v1.0.6`** (`febecb892435c544e539f44d0adefd580076dd3e`) specifies OpenID4VCI/VP + ISO/IEC 18013-5 `mDoc` `age_over_18` (`bool`) single-use batches (30 recommended, 3-month max validity; Section 3.4.1–3.4.3, Section 4.1.1), marks ZKP as **experimental** (Section 7, Annex B), and places LoA "high", revocation/refresh-token re-issuance, RP trusted lists, and AVI attestations **out of scope** (Annex A, `A.3 Out of Scope`). Post-`v1.0.6` untagged `main` (`8b9728752bd8d8eede6077ade4be8900949de2d9`, 2026-09-02) promotes Frigo & shelat ECDSA ZKP (Section 7) with plain ISO mDoc fallback. Generic OpenID4VP/wallets do not automatically provide unlinkability unless designed with ZKP or single-use batch credentials. **Inapplicable in India.**
- **UK Ofcom & UK ICO (jurisdictional scope):** Ofcom (*Statement: Age Assurance and Children's Access*, Jan/Apr 2025; HEAA PDF updated Oct 2026) and ICO (*Children's Code* Jan 2024 Opinion) are **UK statutory benchmarks**, **not Indian law**, cited only as technical/privacy reference points on data minimization and fairness.

---

## 4. Privacy, replay, session binding, and deduplication

| Mechanism | Captured-response replay protection | Session / account binding | Confidence about presenting person | Fresh presentations across multiple Day accounts |
| --- | --- | --- | --- | --- |
| **EU AV Blueprint (`v1.0.6` / `8b97287`) [EU only]** | Challenge `nonce` / `session_transcript` bound to presentation | Server links nonce/state to Day `user_id` & `sid` | Proves possession of enrolled AVI; does not prevent device handoff | **Allowed by design:** Single-use batch (30) and ZKP are **unlinkable**; receipt digests **cannot** block one person creating multiple Day accounts |
| **CAMARA `kyc-age-verification` (`r2.3`) [Candidate `1B`]** | OAuth state/PKCE + `x-correlator` + server attempt tracking | Ties check to Day user's verified phone (`D-004`/`B03`) | Checks **contract holder only**, not Day applicant (family/shared SIMs pass) | **Linkable via phone number** (`B03` governs phone uniqueness, not the receipt digest) |
| **DigiLocker OAuth (`API Setu`) [Candidate `1A` unverified]** | OAuth 2.0 `state` / PKCE + short-lived auth code | Ties OAuth redirect to Day `user_id` & `sid` | Proves control of DigiLocker OTP/PIN session; proxy sharing possible | Only linkable if a persistent ID is returned (which conflicts with `G-02`); unlinkable virtual tokens **cannot** stop multi-accounting |
| **Credit Card Auth (e.g., Yoti)** | Server `attempt_id` + signed provider callback/token | Ties provider session to Day `user_id` & `sid` | Proves card credential/OTP control; ICICI `12+` add-on or borrowed family card passes | Card fingerprint/token is **linkable personal financial data** (`G-02`/`G-06`); still does not prove unique adult identity |

- A server **nonce** prevents captured-response replay and correlates an attempt to a Day session; **it never proves human identity**.
- Any **linkable receipt identifier or keyed digest** is **personal data** (`G-02`/`G-06` privacy impact). Unlinkable presentations **cannot** deduplicate humans across multiple accounts; Day relies on `B03` verified-phone rules (`D-004`) rather than pretending an eligibility receipt prevents multi-accounting.

---

## 5. Proposed public-age model (`D-021` / `B02-N3`)

### 5.1 Separating declared public age from 18+ assurance

A threshold result (`over_18 = true`) never proves a user's exact integer age. Under `D-003`, public profile attributes are **name and age only**—Day must **not** substitute an age band, expose birth year or DOB, or show a "verified adult" badge.

### 5.2 Provenance model (`P1`) and withdrawal of `C2` default recommendation

- **Why exact automatic increments fail without DOB:** Without storing DOB (or birth month/year), Day cannot know which calendar day a user's age increments. Furthermore, **optional reminders can be ignored indefinitely**, leaving static ages stale across years without any bounded staleness guarantee.
- **Model `P1` (Proposed baseline under no-DOB rule):** User supplies integer `declared_age >= 18` (`D-002` is the only approved numeric bound; any technical upper validation bound is deferred to `D-021`/`B04` without adopting an arbitrary `120` limit). Recorded alongside private `age_confirmed_at`. Public UI shows `Name, Age` plainly with **no** verified badge.
- **Alternative `P2` (Requires `G-02` DOB override):** Store private `date_of_birth` at Day to compute exact integer age on birthdays automatically. **Blocked by `D-005`/`G-02`.**
- **`C2` recommendation withdrawn (`B02-N3`):** Earlier drafts recommended `C2` ("hide from discovery") as the default missed-confirmation rule. **`C2` is withdrawn as a default recommendation** pending human policy selection under `D-021`/`G-05`/`G-06`, and UI designers must **not** implement `C2` (keep identity/age flows as placeholders only). Instead, the matrix below records all three proposed missed-confirmation options neutrally, ensuring **zero side effects on B01 request status, occupancy, ownership, or meetup lifecycle**:

| Surface / Access | `C1` — Soft Reminder Only (Proposed) | `C2` — Withdrawn Default; Profile/New-Action Visibility Option (Proposed, Gated `G-06`) | `C3` — Pause New Writes Option (Proposed, Gated `G-05`) |
| --- | --- | --- | --- |
| **User's own profile & `declared_age`** | Visible to self; annual non-blocking prompt (`age_confirmed_at` stale) | Visible to self with confirmation prompt; **hidden from non-counterpart discovery** | Visible to self with confirmation prompt |
| **Existing hosted meetups (B01 state)** | **Unchanged** (active until start/cancel) | **Unchanged** (no auto-cancel or ownership change) | **Unchanged** (no auto-cancel or ownership change) |
| **Existing pending & approved participation (B01)** | **Unchanged** | **Unchanged** (no status/occupancy mutation; approved seats retained) | **Unchanged** (pending/approved/withdrawal per B01 preserved) |
| **`D-013` organizer & requester access** | **Unchanged** | **Preserved** (`D-013` counterparts on existing shared plans still see authorized `display_name` + stale `declared_age`—cannot claim bounded freshness) | **Preserved** |
| **New discovery, hosting, incoming & outgoing requests** | Permitted | **Paused** (new hosting & new outgoing requests paused; existing hosted plan incoming requests follow B01 until start/cancel) | **Paused** (new hosting & new outgoing requests paused until confirmed) |
| **What existing counterparts see** | `display_name` + `declared_age` (may be stale indefinitely) | On existing `D-013` plans: `display_name` + `declared_age` (stale until confirmed); hidden from uninvolved discovery | `display_name` + `declared_age` (may be stale until confirmed) |
| **Confirmation & recovery** | User taps "Confirm/Update age" -> updates `age_confirmed_at` | User confirms/updates integer `>= 18` -> discovery visibility & new writes resume immediately | User confirms/updates integer `>= 18` -> new writes resume immediately |

---

## 6. Complete data, transient processing, and operations inventory

> All proposed items below are **Proposed** only—none are approved schemas, wire fields, or retention policies (`D-019`, `D-020`, `D-021`).

| Item / Operation | Purpose | Source | Linkage | Access / Readers | Proposed retention / deletion | Transient processing & approval deps |
| --- | --- | --- | --- | --- | --- | --- |
| `user_id`, `display_name`, `google_sub`, `verified_phone` | Existing identity, public name, mandatory phone (`D-003`/`D-004`) | Auth / B03 | Primary key | Internal auth (`user_id`/`google_sub`/`phone`); Public (`display_name`) | Account lifetime (`D-019`) | Managed in B03 (`D-022`) |
| `declared_age`, `age_confirmed_at` | Public integer age (`>=18`) & confirmation prompt tracking | User input (`>=18`); server UTC | `user_id` | Public when eligible (`declared_age`); private self/backend (`age_confirmed_at`) | Cleared/anonymized on account deletion (`D-019`) | No DOB (`D-021`, `G-06` if `C2`) |
| `eligibility_attempts` (`attempt_id`, `state_nonce_digest`, `method_ref`, `started_at`, `expires_at`, `outcome_status`) | In-flight reconciliation, replay defense, idempotency | Server + provider callback | `user_id` + `sid` | Backend eligibility service only | Short TTL (proposed 24h–7d after terminal state) (`D-019`) | Redirect/callback tokens discarded immediately (`D-020`) |
| `eligibility_status`, `eligibility_method_ref`, `eligibility_checked_at`, `eligibility_expires_at` | Gate plan/join access & trigger recheck | Eligibility state machine | `user_id` | Backend guard + self-view (never peers) | Account lifetime + audit window (`D-019`) | `D-020`, `D-019` |
| `assurance_receipt_ref` | Keyed digest of provider transaction/correlation ID for **idempotency & dispute lookup** (linkable **personal data**) | Provider response ID | `user_id` | Backend eligibility + security audit | Bounded audit TTL (`D-019`); deleted on account removal | Does **not** stop multi-accounting on unlinkable rails (`D-020`, `D-019`) |
| `eligibility_cooldown_until` | Rate-limit retries after `DOES_NOT_MEET_AGE` without permanent ban | Server policy | `user_id` | Backend eligibility guard + self-view | Deleted when expired or account deleted (`D-019`) | Requires `G-05` + `D-019` |
| `review_cases` (`review_case_ref`, `structured_reason_code`, `free_text_note`, `resolved_by`, `resolution_code`, `resolved_at`) | Handle false rejections, timeouts, disputes (`D-018`) | User dispute + support agent | `user_id` + `attempt_id` | User (own case ref/status) + restricted support role | Bounded support TTL (`D-019`) | **Warning:** `free_text_note` **can contain user-entered PII** (never call it "non-PII"); prefer `structured_reason_code` and input warnings |
| **Support manual override operation** | Resolve proven technical/provider errors without becoming an **age-assurance bypass** | Restricted support/ops role | `review_case_ref` -> `user_id` | Dual-approved / audited ops only | Immutable audit metadata (`D-018`/`D-019`) | **Must NOT bypass `D-002`:** support cannot mark `ELIGIBLE` on say-so alone; only unlock a fresh retry or act on documented accredited evidence (`D-018`, `G-04`, `G-05`) |
| **Transient external inputs** (PAN/CVV/DOB, DigiLocker XML, OAuth tokens) | External check execution only | User -> Provider | Provider session | External provider only (**Day never logs/stores**) | Subject to provider DPDP/privacy policy | Requires `G-02`/`G-04`/`G-07` before enabling |

---

## 7. Proposed eligibility lifecycle and unknown outcomes

### 7.1 Proposed states (design concepts, not approved API enums)

1. `NOT_EVALUATED`
2. `EVALUATION_IN_PROGRESS`
3. `ELIGIBLE`
4. `UNABLE_TO_DETERMINE`
5. `DOES_NOT_MEET_AGE`
6. `RECHECK_NEEDED`
7. `PROVIDER_UNAVAILABLE_OR_DISPUTED`

### 7.2 Transitions and unknown-outcome reconciliation (`B02-N2`, `B02-R6`)

> Note: Transitions into `ELIGIBLE` or `DOES_NOT_MEET_AGE` below apply **only if and when** the human approves an assurance method under `D-020`/`G-04` that reliably binds the Day applicant. A raw CAMARA contract-holder signal alone is **not** treated as an authoritative applicant-age finding (`B02-N2`).

| Transition | Actor / Event | Evidence & Reconciliation | Permitted Access | Uncertainty-Aware User Message | Recovery & Unresolved Decision |
| --- | --- | --- | --- | --- | --- |
| `NOT_EVALUATED` -> `EVALUATION_IN_PROGRESS` | Phone-verified user starts future approved check | Server creates `attempt_id` + single-use nonce bound to `user_id`/`sid` | Auth/setup only; no plans/joins | "Checking your 18+ eligibility. Follow the instructions from the check service." | Cancel / return (`D-020`, `B03`) |
| `EVALUATION_IN_PROGRESS` -> `ELIGIBLE` | Valid callback / polled result from an **approved applicant-bound method** | Valid signature + matching active `attempt_id`/nonce + approved `18+` evidence | Full MVP access once `declared_age` set | "You're eligible to use Day." (no verified badge) | `D-020`, `D-021` |
| `EVALUATION_IN_PROGRESS` -> `UNABLE_TO_DETERMINE` | Provider returns `not_available`, unsupported rail, or non-binding signal insufficient for `ELIGIBLE`/`DOES_NOT_MEET_AGE` | Verified inconclusive code or non-binding response | Restricted (no host/join/public profile) | "We couldn't confirm 18+ eligibility with this option." | Unsupported-user path or `S-REVIEW` (`D-020`, `D-018`) |
| `EVALUATION_IN_PROGRESS` -> `DOES_NOT_MEET_AGE` | Authoritative **applicant-bound** `< 18` signal (never inferred solely from a shared/family contract-holder mismatch) | Valid signed applicant-bound under-18 evidence | Restricted; public profile hidden | "Day is only available to people 18 and older." | Bounded cooldown (`G-05`) or `S-REVIEW` (`D-018`, `D-019`) |
| `EVALUATION_IN_PROGRESS` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Timeout, 5xx error, abandonment before callback, or conflicting responses | `attempt_id` marked `UNCERTAIN`; **backend reconciles via status polling / idempotent webhook** before permitting new attempt | Restricted | **"We could not confirm the result. Check the latest status before trying again."** *(Never promise nothing was charged, saved, or processed; card-hold release depends on issuer.)* | "Check latest status" -> "Try again" / `S-REVIEW` (`D-020`, `G-07`) |
| `ELIGIBLE` -> `RECHECK_NEEDED` | Expiry, issuer revocation, or `B03` phone-change / recycled number | Server clock or `B03` security event | New plan/join writes paused; existing history read-only | "Please reconfirm your 18+ eligibility before creating or joining plans." | Re-run approved check (`D-020`, `D-022`) |
| `ELIGIBLE` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Delayed conflicting callback or user dispute | Conflicting webhook or `review_case_ref` opened | New writes paused pending review | "Your eligibility status is under review." | `S-REVIEW` / fresh check (`D-018`, `G-05`) |
| `RECHECK_NEEDED` / `UNABLE_TO_DETERMINE` / `PROVIDER_UNAVAILABLE_OR_DISPUTED` -> `ELIGIBLE` | Late reconciled success OR fresh check OR audited support retry | Valid reconciled `over_18=true` from approved method for matching `attempt_id` | Full access restored | "Eligibility confirmed. You can continue using Day." | `D-020`, `D-018` |

- **Card holds vs Day billing (`B02-R6`):** If a card-based check is ever approved, distinguish **temporary authorization holds on the user's card** (which depend on the card network/issuer to clear) from **per-verification fees billed by a vendor to Day**; query session/report status APIs before starting duplicate chargeable attempts, and do not promise provider cancellation/deletion without contractual evidence.
- **B03 dependencies:** Sign-out/new-device keeps server `ELIGIBLE` on `user_id`; changing/recycling a mobile number invalidates phone-linked eligibility (`RECHECK_NEEDED`) and never auto-merges accounts (`D-022`).

---

## 8. Frontend and accessibility handoff (placeholders only)

> Design-time UI inventory only; **keep all identity/age flows as non-final placeholders and do NOT instruct designers to implement `C2` or any assurance method**. DOB/document upload, selfie capture, and "verified adult" badges remain **incompatible with current scope**.

| Placeholder State | Visible data | User actions | Next state | Excluded sensitive data | Policy dependencies |
| --- | --- | --- | --- | --- | --- |
| `S-PRE` | Plain explanation of 18+ requirement, pending India method placeholder, and privacy notice | "Continue", "Not now / Sign out" | `S-PROG` | No raw tokens, no DOB/selfie prompts | `D-020` |
| `S-PROG` | Non-blocking progress indicator, safe cancel option | "Cancel" | `S-ELIG`, `S-UNABLE`, `S-UNAVAIL`, `S-UNDERAGE` | No callback URLs or session secrets | `D-020` |
| `S-UNAVAIL` | **"We could not confirm the result. Check the latest status before trying again."** + disclosure that external holds/sessions depend on provider status | "Check latest status", "Try again", "Request review" | `S-PROG`, `S-ELIG`, `S-REVIEW` | No stack traces or raw vendor payloads | `D-020`, `G-07` |
| `S-UNABLE` | Neutral explanation that method could not confirm eligibility (distinct from underage) | "Try another option" (if approved), "Request review" | `S-PROG` or `S-REVIEW` | No match scores or internal error codes | `D-020`, `D-018` |
| `S-UNDERAGE` | Plain 18+ notice, cooldown/review info, sign-out/delete option (`D-019`) | "Request review", "Sign out" | `S-REVIEW` or signed out | No permanent ban claim, no fraud score | `G-05`, `D-018`, `D-019` |
| `S-REVIEW` | `review_case_ref`, structured reason selector, explicit warning **not to enter IDs, DOB, or phone numbers** in optional notes | Select reason -> "Submit" | `PROVIDER_UNAVAILABLE_OR_DISPUTED` | No automatic approval promise | `D-018`, `D-019` |
| `S-ELIG` / `S-AGE-EDIT` | Profile placeholder showing **`Name, Age` only**; integer `Age >= 18` input + confirmation state placeholder (not implementing `C2`) | Save / Confirm age | Discovery / Profile | No verified badge, no photo, no DOB/birth year | `D-021`, `G-06` |
| `S-RECHECK` | Notice explaining reconfirmation needed (expiry or phone change) and paused new writes | "Reconfirm eligibility", "View past plans" | `S-PROG` | No old receipt refs | `D-020`, `D-022` |

**Accessibility:** Plain language, TalkBack live-region announcements on status transitions, `>= 4.5:1` text / `>= 3:1` control contrast, `>= 48dp` touch targets, large-text scaling without clipping, logical focus order, no color-only status encoding, and non-timed recovery screens.

---

## 9. Proposed future acceptance scenarios (not executed tests)

> Future acceptance test matrix for B04/B05/implementation once `D-020`/`D-021` are decided; **not executed here**.

| ID | Scenario | Expected outcome | Dependencies |
| --- | --- | --- | --- |
| `B02-ACC-01` | Phone-verified user in `NOT_EVALUATED` attempts plan creation/join | Blocked at eligibility guard; directed to `S-PRE`; profile hidden | `D-020`, `D-022`, `B04` |
| `B02-ACC-02` | Client sends forged `eligible=true` or Play `TIER_A` outside mandatory laws | Server rejects forged claim and treats `TIER_A` as insufficient (`UNABLE_TO_DETERMINE` / gate retained) | `D-020` |
| `B02-ACC-03` | Non-binding contract-holder signal (if CAMARA evaluated) returns `"true"` or `"false"` without applicant binding | Not treated as authoritative proof of applicant adulthood or applicant underage unless human-approved under `G-04` with binding policy | `D-020`, `G-04` |
| `B02-ACC-04` | Request times out during `EVALUATION_IN_PROGRESS`; user taps "Check latest status" | UI displays uncertainty-aware message (never "nothing charged/saved"); backend reconciles `attempt_id` before allowing retry | `D-020`, `G-07` |
| `B02-ACC-05` | Delayed callback resolves `attempt_id` after UI timeout | Backend reconciles idempotently; conflicting duplicate moves to `PROVIDER_UNAVAILABLE_OR_DISPUTED` | `D-020`, `B05` |
| `B02-ACC-06` | Authoritative applicant-bound `< 18` signal despite `declared_age=21` | Enters `DOES_NOT_MEET_AGE`; public profile hidden; cooldown applied; no permanent ban | `D-020`, `G-05`, `D-019` |
| `B02-ACC-07` | Support agent opens `review_case_ref` for disputed result | Agent sees structured reason + status only; cannot arbitrarily flip to `ELIGIBLE` without audited policy criteria | `D-018`, `G-04`, `G-05` |
| `B02-ACC-08` | `age_confirmed_at` passes renewal window and user misses prompt | Behavior matches whichever `C1`/`C2`/`C3` policy is eventually approved; B01 request/occupancy/lifecycle stay unchanged | `D-021`, `G-06` |
| `B02-ACC-09` | Eligible user views peer profile | Sees `display_name` and integer `declared_age` only; no badge, DOB, phone, or `assurance_receipt_ref` | `D-021`, `G-06`, `B04` |
| `B02-ACC-10` | TalkBack user navigates `S-UNAVAIL` -> "Check latest status" -> `S-REVIEW` | Clear spoken announcements, `>=48dp` controls, non-timed recovery, PII warning read aloud | `D-020`, `D-018` |

---

## 10. Explicit human decision table

| Decision ID & Question | Recommended choice & alternatives | Data / privacy / access / cost consequences | Conflicting or changed requirement | Work unblocked by approval | Work that remains blocked |
| --- | --- | --- | --- | --- | --- |
| **`D-015` (Launch Region — Completed `AP-021`):** Initial MVP launch region | **Confirmed (`AP-021`, 2026-11-26): India.** *(Catalog source/accuracy/licensing remain Deferred.)* | Scopes evaluation to Indian law, DigiLocker/API Setu, Indian telcos, and RBI rules. | None (`AP-021` grants no method, data, spend, or code authority). | Scopes bounded B02 follow-up research to India. | Catalog sourcing (`D-015` catalog part), `D-020`, `G-07`, deployment (`G-10`). |
| **`D-020` / `G-04` Next Bounded Research & Assurance Standard:** Defer method selection now; authorize zero-spend inquiry + choose acceptable assurance standard? | **Recommended:** Defer method selection/activation now; authorize bounded research into `1A` (DigiLocker/API Setu attribute-only capability) & `1B` (Indian MNO CAMARA `r2.3` availability/pricing), and confirm `G-04` applicant-binding rules.<br>**Alts:** (a) Open `G-02` for processor-transient DigiLocker/PAN DOB parsing if `1A` unavailable; (b) Revisit `D-002`/`D-005` under `G-01`/`G-02`. | **Deferral:** Zero unverified vendor commitment or privacy breach; avoids adopting non-binding checks blindly.<br>**`G-02` Alt:** Transmits DOB/ID/photo at processor.<br>**`G-01`/`G-02` Alt:** Relaxes `18+` proof or no-biometric rule. | Deferral preserves all current rules (`D-002`, `D-005`). Alternatives require explicit `G-01`/`G-02`/`G-04` approvals. | Authorizes zero-spend vendor/API documentation verification for India. | Vendor contracts/spending (`G-07`), `B04`/`B05` identity/eligibility implementation, live checks. |
| **`D-021` / `G-06` Public Age & Missed Confirmation:** Approve `P1` and select `C1` vs `C2` vs `C3` (or `P2` DOB) plus upper validation bound? | **Recommended:** Approve `P1` (self-declared integer `>= 18`, no verified badge, no arbitrary `120` fixed rule) and explicitly choose `C1` (soft prompt), `C2` (hide discovery only, preserving B01/`D-013`), or `C3` (pause new writes).<br>**Alt:** `P2` (store private DOB). | `C1`: unbounded age drift. `C2`/`C3`: enforces refresh without touching B01 state; `D-013` peers still see existing stale age. `P2`: exact birthdays, adds private DOB storage (`G-02`). | `P1` preserves `D-003`/`D-005`; `C2`/`C3` require `G-06`/`G-05`; `P2` requires `G-02`. | Unblocks `B04`/`B05` public-profile age semantics (with `D-020`/`D-022`). | Full `B04`/`B05` identity contracts remain blocked on `D-020` & `B03`. |
| **`D-018` / `D-019` / `G-05` Lifecycle, Support & Retention:** Approve cooldown, non-bypassable support overrides, and TTLs? | **Recommended:** Bounded cooldown (no permanent ban), structured-reason support cases with PII warnings and audited retry-unlock-only overrides, short attempt/receipt TTLs. | Prevents undocumented support bypasses and indefinite retention of linkable attempt/receipt IDs. | None (Deferred `D-018`/`D-019`; gated `G-05`). | Unblocks `B04`/`B05` support/cleanup design. | Production ops & release before public launch. |

---

## 11. Research sources, reproducibility record, and Cloud closure tables (`B02-N6`)

### 11.1 Complete primary sources inspected (no abbreviated URLs)

| Complete URL | Type / Version / Date | Supporting passage / section | Access status & limitations |
| --- | --- | --- | --- |
| `https://developer.android.com/google/play/age-signals/overview` | Vendor docs (`0.0.6`, Terms Oct 2025, updated `2026-11-18` UTC) | *How to use Play Age Signals API*, *Terms of service* (no ads/marketing/profiling/analytics), *Data safety* | `HTTP 200`; free API |
| `https://developer.android.com/google/play/age-signals/use-age-signals-api` | Vendor integration docs (`com.google.android.play:age-signals:0.0.6`, updated `2026-11-19` UTC) | *Integrate Play Age Signals API into your app* (API level 23+) | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/request-age-signals` | Vendor workflow guide | `getApplicableAgeFeatures()` (`MANDATORY_SHARING` vs `[]`), `requestAgeSignalsAccess()` (`SHARED`, `NOT_SHARED`, `VERIFICATION_REQUIRED`), `checkAgeSignals()` | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/understand-age-signals-responses` | Vendor response guide (updated `2026-11-18` UTC) | *Age signals response fields* (`TIER_A`–`TIER_D`), *Example 1*–*Example 6* (adult Digital ID/card returning `TIER_A` on optional sharing; supervised `TIER_B`; declined `NOT_SHARED`) | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/release-notes` | Vendor changelog (updated `2026-11-19` UTC) | `0.0.4` (July 2026) deprecated/removed `userStatus`; `0.0.6` (Nov 2026) added `getApplicableAgeFeatures()` | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/reference/com/google/android/play/agesignals/AgeSignalsResult` | Vendor API ref (updated `2026-11-18` UTC) | `ageLower()`, `ageRangeSource()`, `ageUpper()`, `installId()`, `significantChangeApprovalDate()`, `significantChangeStatus()` | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/reference/com/google/android/play/agesignals/model/AgeRangeSource` | Vendor API ref (updated `2026-11-18` UTC) | `UNSPECIFIED (0)`, `TIER_A (1)`, `TIER_B (2)`, `TIER_C (3)`, `TIER_D (4)` | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/reference/com/google/android/play/agesignals/model/AgeSignalsStatus` | Vendor API ref (updated `2026-11-18` UTC) | `UNSPECIFIED (0)`, `SHARED (1)`, `NOT_SHARED (2)`, `VERIFICATION_REQUIRED (3)` | `HTTP 200` |
| `https://developer.android.com/google/play/age-signals/reference/com/google/android/play/agesignals/model/ApplicableAgeFeature` | Vendor API ref (updated `2026-11-18` UTC) | `MANDATORY_SHARING (1)` | `HTTP 200` |
| `https://support.google.com/accounts/answer/1333913?hl=en` | Vendor end-user help (accessed `2026-11-26`) | *Update your account to meet age requirements* (14-day grace, 30-day deletion, ID/card/region-dependent selfie) | `HTTP 200`; flagged-account flow only |
| `https://github.com/camaraproject/KnowYourCustomerAgeVerification/blob/r2.3/code/API_definitions/kyc-age-verification.yaml` | OpenAPI `0.3.0` spec (`r2.3`, published `2026-11-20`, commit `d13c01c038816d1097e58f87655a3be939974070`) | `POST /verify`, `Note2`, `Note3`, *Identifying the phone number from the access token* (2-leg vs 3-leg `phoneNumber` rules), `AgeCheck` string enum | `HTTP 200`; **Sandbox specification only** |
| `https://github.com/camaraproject/KnowYourCustomerAgeVerification/blob/r2.3/README.md` | CAMARA repo README (`r2.3`, commit `d13c01c038816d1097e58f87655a3be939974070`) | *Scope* (contract holder of subscription), Sandbox API status, `kyc-age-verification 0.3.0` | `HTTP 200` |
| `https://www.gsma.com/newsroom/press-release/indian-mobile-operators-help-online-businesses-combat-scams-and-identity-theft-through-new-federated-network-services-supported-by-gsma-open-gateway/` | Industry announcement (accessed via search `2026-11-26`) | Airtel, Jio, Vi federated Number Verification & SIM Swap under GSMA Open Gateway | `HTTP 403` to automated `curl`; commercial Indian `kyc-age-verification` unverified |
| `https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa` | Indian Ministry portal (`G.S.R. 846(E)`, published `2025-11-13`) | Official Gazette Rules 1 (18-month commencement = `2027-05-13`) and 10 (verifiable parental consent for children's personal data via Digital Locker / virtual token) | Portal returned SPA HTML (`3137` bytes) to `curl`; earlier direct PDF URL returned `HTTP 404`; Rule 1 & Rule 10 summary verified via `search_web` |
| `https://partners.apisetu.gov.in/` and `https://blog.apisetu.gov.in/kyc-benefits-with-apisetu-gateway/` | Indian government API portal & blog (accessed `2026-11-26`) | OAuth 2.0 partner onboarding for DigiLocker document pulls (Aadhaar/PAN contain DOB/name/photo) | `HTTP 200`; attribute-only `over_18` token API unverified |
| `https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12835&Mode=0` | RBI Circular `RBI/2025-26/26 DOR.MCS.REC.17/01.01.003/2025-26` (`2025-04-21`) | Para 2: guardian accounts at any age; conditional independent deposit operation & ATM/debit cards at age `10+`; fresh operating instructions, specimen signature, and balance confirmation (if guardian-operated) upon attaining age 18 (with ongoing KYC due diligence per Master Direction on KYC, 2016) | `HTTP 200` |
| `https://rbi.org.in/Scripts/BS_CircularIndexDisplay.aspx?Id=12620` | RBI Master Direction Amendment (`RBI/2023-24/132`, `2024-03-07`, amending `2022-04-21` Master Direction) | Credit & Debit Card Issuance and Conduct framework (add-on card definition & conduct rules) | `HTTP 200` |
| `https://www.npci.org.in/uploads/UPI_OC_No_201_A_FY_2025_26_Introduction_of_UPI_Circle_Delegated_Payments_for_secondary_users_Full_Delegation_Additional_Requirements_ba7e414c1a.pdf` and `https://www.npci.org.in/uploads/UPI_Consolidated_Circular_f9c023a0ef.pdf` | NPCI Circulars (`NPCI/UPI/2024-25/OC201` & Consolidated Circular) | UPI Circle delegated payments (Full Delegation `₹15,000`/month, `₹5,000`/txn; Partial Delegation; includes children/minors as secondary users) | `HTTP 403` to automated `curl`; verified via `search_web` |
| `https://www.hdfc.bank.in/credit-cards/add-on-card`, `https://www.sbicard.com/en/faq/add-on-card.page`, `https://www.icici.bank.in/personal-banking/cards/credit-card/faqs` | Indian issuer product pages (accessed `2026-11-26`) | HDFC add-on `18 to 80 years`; SBI add-on `above 18 years` (Aadhaar + DigiLocker); ICICI primary `18+`, Plus Add-On **`12 years and above`** | `HTTP 200` for all three |
| `https://developers.yoti.com/age-verification/credit-card` and `https://developers.yoti.com/age-verification/mobile` | Vendor developer docs (accessed `2026-11-26`) | Yoti credit card flow collects name, DOB, postcode, PAN, CVV + temporary hold (e.g., `30p` UK) | `HTTP 200` SPA shells (`20826` bytes); details via `search_web`; B2B pricing unpublished |
| `https://docs.stripe.com/identity` and `https://docs.stripe.com/identity/verification-checks` | Vendor developer docs (accessed `2026-11-26`) | Document checks, Selfie checks (biometric), ID number checks (US SSN + Name + DOB) | `HTTP 200`; India pricing unverified from static HTML |
| `https://github.com/eu-digital-identity-wallet/av-doc-technical-specification/blob/v1.0.6/docs/architecture-and-technical-specifications.md`, `https://github.com/eu-digital-identity-wallet/av-doc-technical-specification/blob/v1.0.6/docs/annexes/annex-A/annex-A-av-profile.md`, `https://github.com/eu-digital-identity-wallet/av-doc-technical-specification/blob/v1.0.6/docs/annexes/annex-B/annex-B-zkp.md`, `https://github.com/eu-digital-identity-wallet/av-doc-technical-specification/blob/8b9728752bd8d8eede6077ade4be8900949de2d9/docs/architecture-and-technical-specifications.md` | EU AV Blueprint specs (`v1.0.6` `febecb89`; `main` `8b97287` `2026-09-02`) | `v1.0.6` Sec 3.4/4.1/7 + Annex A (`A.3 Out of Scope`) + Annex B (experimental ZKP); `main` Sec 7 ZKP with mDoc fallback. `ageverification.dev` timed out (`HTTP 000`) | `HTTP 200` on GitHub; EU eIDAS only (inapplicable in India) |
| `https://www.ofcom.org.uk/online-safety/protecting-children/statement-age-assurance-and-childrens-access` and `https://ico.org.uk/about-the-ico/media-centre/news-and-blogs/2024/01/ico-publishes-updated-commissioner-s-opinion-on-age-assurance-for-the-children-s-code/` | UK regulators (Ofcom Jan/Apr 2025, PDFs Oct 2026; ICO Jan 2024) | Non-biometric HEAA criteria, data minimization, unbanked fairness benchmark (ICO guidance subpage returned `HTTP 405` to `curl`) | `HTTP 200` on listed pages; **UK law only (not Indian law)** |

### 11.2 Codex Cloud `B02-N1`–`B02-N6` correction closure table

| Finding ID | Change made | Section and exact evidence | Remaining uncertainty | Human decision / further research needed |
| --- | --- | --- | --- | --- |
| **`B02-N1`** | Cited exact DPDP Rules, 2025 notification `G.S.R. 846(E)` (`2025-11-13`), Rule 1 commencement (`2027-05-13` for Rule 10), and Rule 10 subject (verifiable parental consent for children's personal data); separated legal text from unverified DigiLocker `over_18` exploration. | Sections 1.3, 3.2, 11.1 (`G.S.R. 846(E)`, Rule 1, Rule 10, MeitY portal) | Whether API Setu / DigiLocker offers a commercial attribute-only `over_18` virtual token without Aadhaar XML PII | Bounded zero-spend inquiry (`D-020` research) into API Setu / DigiLocker capabilities |
| **`B02-N2`** | Demoted `1A`/`1B` to unverified research candidates; documented all three CAMARA binding gaps (`true`!=adult, `false`!=underage, consent/OTP don't close gap); removed authoritative applicant claims from lifecycle/scenarios; recommended **deferring method selection/activation**. | Sections 1.3, 3.1, 3.2, 7.2, 9, 10 (CAMARA `r2.3` `README.md`, `POST /verify`, `Note3`) | Indian carrier deployment & pricing for `kyc-age-verification`; whether any non-biometric Indian rail achieves sufficient binding | `D-020` / `G-04` standard & binding decision + bounded India research authorization |
| **`B02-N3`** | **Withdrew `C2`** as recommended default; added full access/visibility matrix across all 7 surfaces preserving B01 state and `D-013` access with no bounded-freshness claim; kept frontend placeholders without instructing `C2`; **removed arbitrary `120` max age**. | Sections 5.2, 8, 9, 10 (`D-002`, `D-003`, `D-013`, B01 invariants) | Desired trade-off between `C1` unbounded staleness, `C2` discovery hiding, `C3` write pausing, or `P2` private DOB | Human decision under `D-021`, `G-05`, `G-06` (and `G-02` if `P2`) |
| **`B02-N4`** | Checked `Example 1`–`Example 6` and `AgeRangeSource` (`TIER_A`–`TIER_D`); removed false inference that missing `MANDATORY_SHARING` implies Google holds self-declared data only; included supervised `TIER_B` and `NOT_SHARED` cases; framed conservative rule around sufficiency of returned signal for Day. | Sections 1.3, 3.1, 3.2, 9, 11.1 (`understand-age-signals-responses` `Example 1`–`6`, `AgeRangeSource`, `AgeSignalsStatus`) | Whether Google will expand `MANDATORY_SHARING` to India in future | None for India MVP today (Play signals insufficient as standalone proof) |
| **`B02-N5`** | Distinguished deposit ownership vs conditional minor operation (`RBI/2025-26/26`, `10+`), UPI Circle minor delegation (`NPCI OC201`), primary vs issuer-specific add-on cards (HDFC `18+`, SBI `18+`, ICICI Plus `12+`), and card control vs applicant binding; removed unquantified "excludes most" claim; scoped Yoti card check strictly to Yoti. | Sections 1.2, 1.3, 3.1, 3.2, 11.1 (`RBI/2025-26/26`, `RBI/2023-24/132`, `NPCI OC201`, HDFC/SBI/ICICI pages, Yoti card docs) | Quantified Indian young-adult credit-card exclusion rate; Yoti SPA internal details & enterprise pricing | `G-04` / `G-07` if card checks are ever reconsidered |
| **`B02-N6`** | Replaced every `.../` abbreviated URL with full `https://...` URLs; fixed EU Annex A (`annex-A/annex-A-av-profile.md`) and Annex B paths pinned to `v1.0.6` (`febecb89`) and `main` (`8b97287`); cited supporting sections/passages and labeled spec/experimental/vendor/deployed/unknown status separately. | Sections 3.2, 11.1 (all 20+ exact URLs & commit/tag pins) | Inaccessible/SPA/geo-routed pages (`ageverification.dev`, MeitY SPA, GSMA `403`, NPCI `403`, Yoti SPA, Stripe India pricing) | Direct vendor/portal documentation access during authorized `D-020` research |

*(Prior `B02-R1`–`B02-R8` corrections—processing-layer separation, replay/session-binding/deduplication separation, uncertainty-aware timeout/reconciliation messaging, and full data/operations inventory—are preserved across Sections 1.1, 4, 6, and 7.)*
