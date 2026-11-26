# B02 — Eligibility (18+) and Public-Age Design Proposal

> **Status: Proposed; awaiting human decisions.** Prepared under `AP-020` on 2026-11-26. This document makes no policy approval, does not authorize personal-data collection, vendor activation, spending, or implementation, and does not alter frozen `docs/api/openapi.yaml`. `D-020` and `D-021` remain **Blocked** until human decisions resolve them.

## 1. Executive recommendation and confidence/limitations

### Plain feasibility conclusion

**No single currently available non-biometric adulthood-assurance mechanism satisfies all of Day's unamended constraints simultaneously:**

1. `D-002` / `ID-04` require adulthood assurance stronger than self-declaration, Google sign-in, or mobile OTP.
2. `D-005` prohibits face recognition, face verification, biometric onboarding, profile photographs, and gender inference, and bars DOB, identity documents, or extra personal data without `G-02` / `G-04` approval.
3. `D-015` leaves the launch region unselected; developer timezone/phone format must not be used to infer a launch country.
4. `G-07` prohibits paid external services or recurring vendor spend without explicit approval.

Every credible non-biometric 18+ assurance rail documented in current primary sources fails at least one of those constraints today:

- **Upstream document/KYC reliance:** Even privacy-preserving rails where Day receives only a boolean or zero-knowledge proof (e.g., EU Age Verification Blueprint / EUDI Wallet, GSMA CAMARA Mobile Network Operator KYC, Open Banking age attributes) rely upstream on government ID documents, national eIDs, bank KYC, or telco SIM-registration records held by the issuer/operator.
- **Regional fragmentation:** ZKP digital wallets, CAMARA MNO checks, Open Banking age attributes, and Google Play Age Signals are strictly region- or carrier-dependent; none provides uniform global coverage without first selecting a launch region (`D-015`).
- **Collection or exclusion conflicts:** Credit-card checks exclude unbanked/debit-only young adults and process PAN/cardholder details at a payment processor; database/credit-bureau lookups require user-supplied legal name, DOB, and national ID/SSN (`G-02` conflict); Google Play Age Signals returns verification signals only in specific legally mandated jurisdictions (e.g., Texas, Utah, Louisiana) and uses ID, credit card, or facial estimation upstream.

### Recommended conditional architecture (pending human decisions)

Do **not** weaken `D-002` to self-declaration and do **not** introduce biometric/face-scan methods (`D-005`). Instead, once a launch region is chosen (`D-015`), pursue a **minimized non-biometric cascade** paired with a **decoupled public-age model**:

1. **Adulthood assurance (`D-020`) — Candidate Architecture `M-CASCADE` (Conditional):**
   - **Primary rail (where supported in the chosen launch region):** Privacy-preserving **Reusable Digital ID / ZKP threshold proof** (e.g., EU Age Verification Blueprint / EUDI Wallet `is_over_18` ZKP or equivalent OpenID4VP selective-disclosure wallet), receiving only a cryptographic 18+ attestation without DOB, name, or ID document data at Day. *Requires human confirmation (`G-04`) that upstream document/eID onboarding at an independent wallet issuer is acceptable when Day receives zero raw documents or DOB.*
   - **Secondary non-biometric rail:** **MNO / CAMARA `kyc-age-verification`** reusing the account's mandatory verified mobile number (`D-004`), paired with **Open Banking 18+ attribute check or Credit Card 0-value check** as fallback for prepaid/family/MVNO lines (`not_available`). *Requires launch-country confirmation (`D-015`), `G-04` method approval, and `G-07` commercial/spending approval.*
   - **If Day requires immediate global or non-eID/non-MNO coverage:** The human must explicitly choose one of three policy departures recorded in Section 8: (a) constrain launch to a supported region (`D-015`), (b) approve a processor-tokenized document-only or database check under `G-02`/`G-04`/`G-07`, or (c) revisit `D-002`/`D-005` under `G-01`/`G-02`.
2. **Public age (`D-021`) — Recommended Model `P1` (Self-Declared Public Integer Age, Decoupled from Assurance):**
   - Keep `display_name` and integer `declared_age >= 18` as the only public profile attributes (`D-003`), with **no DOB collection**, **no age band**, **no birth year**, and **no "verified adult" badge**.
   - Prompt the user for an annual confirmation/update using a private confirmation timestamp (`age_confirmed_at`). Acknowledge plainly that without storing DOB (or birth month/year), exact automatic birthday increments are impossible without up to ~364 days of drift.

### Confidence and limitations

- **High confidence** in regulatory criteria (Ofcom HEAA, UK ICO Children's Code Opinion), Google Play Age Signals API constraints, Stripe Identity published pricing/flows, CAMARA specification semantics, and architectural impossibility of automatic exact-age increments without DOB.
- **Medium/uncertain confidence** on commercial enterprise pricing for Yoti and CAMARA MNO aggregators (unpublished flat rates; quote-based), exact country-by-country carrier participation rates as of late 2026, and exact rollout completeness of national EU Age Verification Blueprint wallets prior to the Commission's 2026-12-31 target date.

---

## 2. Requirements and decision traceability

| Requirement / Gate | Source | Impact on B02 Design |
| --- | --- | --- |
| Minimum age 18+; self-declared age, Google, OTP do not prove adulthood | [decision-register.md](../../governance/decision-register.md) `D-002`, `D-004`; [requirements.md](../requirements.md) `ID-01`, `ID-03`, `ID-04` | Disqualifies self-declaration, terms checkboxes, Google-only, and SMS OTP as 18+ assurance. |
| Public profile attributes are name and age only; no photo | `D-003`, `PF-01`, `S-004` | Preserves integer `age` alongside `display_name`; bars age bands, birth year, photos, and verification badges unless `G-06` approves a change. |
| Phone numbers, Google subjects, sessions, verification details stay private | `D-003`, `D-004`, `G-06`; [privacy-and-security.md](../../security/privacy-and-security.md) | Assurance references, outcomes, timestamps, and phone checks must never appear in public profiles, plan summaries, or logs. |
| No face recognition/verification, biometrics, photos, gender inference; no DOB/documents/extra PII without gate | `D-005`, `G-02`, `G-03` | Bars facial age estimation and selfie-liveness checks (`D-005`). Any processor-side or Day-side DOB/document/ID-number collection requires `G-02`/`G-04`. |
| Launch region unselected; catalog/ops deferred | `D-015` | Prevents choosing a country-specific rail (e.g., BankID, Aadhaar/DigiLocker, US-only SSN, or EU-only eID) without recording the dependency. |
| Retention/deletion/moderation unresolved | `D-018`, `D-019` | Retention durations, deletion propagation, and appeal operations are proposed only and gated before launch. |
| Google + mandatory mobile OTP; linking/recovery/provider unresolved | `D-004`, `D-022`, `D-023` | B03 owns auth states, linking, and recycled-number rules; B02 defines eligibility-state coupling points only. |
| Frozen historical specs non-implementation-ready | [openapi.yaml](../../api/openapi.yaml), [database-design.md](../../data/database-design.md), [ADR 0004](../../adr/0004-google-identity-and-day-sessions.md), [ADR 0007](../../adr/0007-private-coordination-and-minimal-data.md) | B02 makes no wire-schema or SQL-migration changes; B04/B05 consume approved B02/B03 outputs later. |
| Paid resources / external assurance gated | `G-04`, `G-07` | No vendor contract, signup, live test, or spend is authorized here. |

---

## 3. Alternatives and evidence comparison

Each candidate below is evaluated across its **entire processing chain** (at Day and at any external provider/issuer, including transient inputs).

### 3.1 Candidate summary matrix

| Candidate | Establishes 18+? | Biometrics anywhere in flow? | Documents / DOB anywhere in flow? | Region / platform scope | Current Day compatibility |
| --- | --- | --- | --- | --- | --- |
| **B1. Self-declaration / age gate** | No | No | No (unless DOB asked) | Global | **Fails `D-002`/`ID-04`** (baseline only) |
| **B2. Google Sign-In + Mobile OTP** | No | No | No | Global (where OTP/Google work) | **Fails `D-002`/`D-004`** (baseline only) |
| **A. Google Play Age Signals API (Beta)** | Jurisdiction-dependent only | Upstream Google may use facial age estimation | Upstream Google may use ID or credit card | Regulated jurisdictions only (e.g., TX, UT, LA); Android Play only | **Incompatible as standalone global proof** (`D-015`, ToS limit, upstream biometrics/ID) |
| **B. Reusable ZKP Digital ID (EU AV Blueprint / EUDI Wallet)** | Yes (cryptographic threshold) | Optional/wallet-dependent at issuer | **Yes upstream** at issuer onboarding (national eID, passport, ID card, or bank app) | EU/participating Member States (late 2026 rollout) | **Compatible at Day boundary**; requires `D-015` + `G-04` confirmation on upstream issuer docs |
| **C. MNO / CAMARA KYC Age Verification** | Account-holder age check only | No | **Yes upstream** in MNO SIM-KYC records | Carrier/country-dependent; requires verified mobile | **Partial**: weak user-to-subscriber binding; requires `D-015`, `G-04`, `G-07` |
| **D. Open Banking Age Attribute Check** | Yes (bank-verified adult account) | No (bank SCA may use device lock) | **Yes upstream** in bank KYC records | Region-dependent (UK/EU/Nordics) | **Partial**: excludes unbanked; requires `D-015`, `G-04`, `G-07` |
| **E. Credit Card 0-Value Auth** | Proxy (primary holder 18+ rule) | No | Credit card PAN/name/billing at processor; bank KYC upstream | Card-issuing markets | **Partial**: excludes credit-invisible; family-card loophole; PCI/`G-04`/`G-07` |
| **F. Database / Credit-Bureau Lookup (e.g., Stripe ID Number)** | Yes (if matched) | No | **Yes at Day/processor input** (name, DOB, address, SSN/national ID) | Country-specific (e.g., US SSN) | **Conflicts with `D-005`/`G-02`** (collects DOB + national ID); thin-file young-adult rejections |
| **G1. Document Upload Only (No Selfie)** | Weak (document validity without holder binding) | No | **Yes at processor** (government ID image + DOB) | ~100+ countries (vendor-dependent) | **Conflicts with `D-005`/`G-02`**; weak against borrowed IDs |
| **G2. Document + Selfie / Facial Age Estimation (Stripe / Yoti)** | Yes (high/medium depending on mode) | **Yes** (face geometry / liveness / age scan) | Document+Selfie: **Yes**; Face scan only: No | Broad | **Disqualified by `D-005`** (strictly no biometrics/selfies) |

### 3.2 Detailed per-candidate assessment

#### Baseline 1: Self-Declaration / Age Checkbox / Terms Attestation
- **Establishes:** User-claimed age or confirmation of reading an 18+ rule.
- **Does not establish:** Actual age, adulthood, or truthfulness; trivially bypassed. Both UK Ofcom (*Guidance on highly effective age assurance*, 2025) and the UK ICO (*Commissioner's Opinion on Age Assurance*, 2024) explicitly reject self-declaration as ineffective.
- **Evidence origin & trust boundary:** Untrusted client input; zero external reliance.
- **Required data:** Day: boolean attestation or declared age. Provider: none.
- **Documents/DOB/biometrics:** None (unless DOB is unnecessarily asked).
- **Coverage, accessibility, error risks:** 100% coverage and high accessibility, but ~100% circumvention risk for underage users.
- **Prerequisites & complexity:** None; trivial to implement.
- **Pricing:** \$0.
- **Compatibility:** **Fails `D-002` and `ID-04`.** Included solely as a non-compliant baseline.

#### Baseline 2: Google Sign-In + Mobile OTP Only
- **Establishes:** Control of a Google account (`iss`/`sub`) and temporary possession of a mobile number via OTP (`D-004`).
- **Does not establish:** Adulthood (`D-002`/`D-004` explicitly state neither proves 18+). Minors routinely operate Google accounts and prepaid/family SIMs.
- **Evidence origin & trust boundary:** Google OAuth/OIDC + SMS/OTP provider.
- **Required data:** Day: Google `sub`, verified mobile number (`B03`). Provider: phone number / Google session.
- **Documents/DOB/biometrics:** None at Day.
- **Compatibility:** **Fails `D-002` and `ID-04`.** Mandatory for login (`D-004`), insufficient for eligibility (`D-020`).

#### Candidate A: Google Play Age Signals API (`com.google.android.play:age-signals`, Beta)
- **Establishes:** In covered jurisdictions only, `AgeSignalsResult.userStatus()` returns `VERIFIED` (verified 18+ by Google Play), `SUPERVISED` (Family Link managed child/teen with `ageLower`/`ageUpper`), `SUPERVISED_APPROVAL_PENDING`, `SUPERVISED_APPROVAL_DENIED`, `DECLARED` (self/parent-declared only), or `UNKNOWN`.
- **Does not establish:** Does **not** verify users outside legally mandated jurisdictions (currently US states such as Texas, Utah, Louisiana, plus rolling regional mandates); `DECLARED` does not prove adulthood; Google explicitly prohibits using Play Age Signals for analytics, advertising, profiling, or purposes beyond compliance with applicable minor-protection laws.
- **Evidence origin, freshness, trust boundary:** Google Play Services on-device/Play backend; Day trusts Google Play Integrity/Signals response. Freshness reflects Google account state; `installId` and `mostRecentApprovalDate` track supervised-account approvals.
- **Required data:** Day receives `userStatus`, `ageLower`/`ageUpper`, `installId`, `mostRecentApprovalDate` (only when applicable). Google processes the user's Google account, Play billing/payments profile, Family Link status, and (when verification is triggered under Google Support answer 1333913) **government ID, credit card, or facial age estimation selfie**.
- **Documents/DOB/biometrics in flow:** **Yes upstream at Google** when a user undergoes Google account age verification (ID upload, credit card, or region-dependent selfie estimation per Google Account Help).
- **Coverage, accessibility, error risks:** Android/Google Play devices only (Android 6.0 / API 23+, compatible with Day's provisional API 26 min SDK); zero coverage outside regulated jurisdictions; inaccessible for unverified users without ID/card/selfie; risk of `DECLARED` being mistaken for `VERIFIED` if adapters are careless.
- **Prerequisites:** Google Play distribution, Android Play Services, user located in a covered jurisdiction, Play Console Data Safety disclosure update.
- **Complexity, outages, exit:** Low Android SDK integration (`com.google.android.play:age-signals`), server verification via Play API/integrity patterns; tied to Google Play jurisdiction rollouts; easy to replace/remove via an adapter boundary because it is signal-only.
- **Pricing:** Free of direct API charge per Google Play documentation; hidden compliance/Play Console maintenance only.
- **Compatibility & approvals needed:** **Cannot serve as Day's primary global 18+ proof** (`D-015` unchosen; non-regulated regions receive no verification; upstream Google flow may use facial estimation or ID). If used selectively as an Android supplemental signal in covered jurisdictions, requires `G-04` and legal/ToS check that Day's own 18+ gate satisfies Google's permitted-use restriction.

#### Candidate B: Reusable Privacy-Preserving Digital ID / ZKP Wallet (e.g., EU Age Verification Blueprint / EUDI Wallet / OpenID4VP)
- **Establishes:** Cryptographic proof (`is_over_18` / threshold unit attestation) signed by a trusted national/accredited issuer, with Zero-Knowledge Proofs (ZKP) and anti-correlation preventing Day and the issuer from linking verifications across sites.
- **Does not establish:** Does not inherently prove the Day account holder did not borrow a wallet device unless bound to a fresh challenge/nonce and user-controlled session; does not reveal exact age unless a separate `age_in_years` claim is explicitly requested and disclosed.
- **Evidence origin, freshness, trust boundary:** Accredited wallet/issuer on an eIDAS / AV Trusted List; presentation verified locally or via verifier endpoint using OpenID4VP / ISO 18013-5 (`mDoc`) / W3C Digital Credentials API. Attestations have issuer-defined validity/revocation windows.
- **Required data:** At Day: cryptographic ZKP presentation + `over_18` boolean + ephemeral challenge nonce (no name, DOB, or document number received). At wallet/issuer onboarding: **national eID, passport, national ID card, or banking app credentials** (per EC October 2025 v2 blueprint specs).
- **Documents/DOB/biometrics in flow:** **Zero at Day**; **yes upstream** during initial wallet bootstrapping at the issuer (and national eID/wallet unlock may use device/wallet biometrics locally on the user's phone, though Day performs no biometric processing).
- **Coverage, accessibility, error risks:** High accuracy and strong anti-spoofing where adopted; low false acceptance. Coverage is currently **regional and transitional** (EU Member State pilots 2025–2026; Commission recommendation targets Member State availability by 2026-12-31; non-EU coverage depends on local mDL/eID standards). Users without supported eID/passport/smartphone NFC face exclusion.
- **Prerequisites:** Selected launch region (`D-015`) with active trusted issuers; Android Digital Credentials API / OpenID4VP integration.
- **Complexity, outages, exit:** Moderate verifier integration (OpenID4VP / ZKP verification library or accredited verifier intermediary); standard-based (`ISO 18013-5`, `OpenID4VP`), so vendor lock-in is low.
- **Pricing:** Open-source EC blueprint software is free; **production verifier/wallet trust-list or intermediary SaaS fees** (if using a commercial verifier rather than self-hosting) are unknown and require vendor quotes (`G-07`). Free to end users in public-sector EU deployments.
- **Compatibility & approvals needed:** Strongest alignment with Day's data minimization at the Day boundary, **but** blocked by `D-015` (launch region unknown) and requires `G-04` confirmation that upstream issuer-held documents/eIDs satisfy Day's policy when Day collects none.

#### Candidate C: Mobile Network Operator (MNO) / CAMARA `kyc-age-verification`
- **Establishes:** Whether the registered mobile subscriber associated with a phone number meets `ageThreshold: 18` in operator KYC records (`ageCheck`: `true` | `false` | `not_available`, optional `verifiedStatus`).
- **Does not establish:** **Critical gap:** does **not** prove the app user is the legal mobile subscriber. A minor using a parent's family-plan SIM, a shared household phone, or a corporate SIM returns `ageCheck: true`. Conversely, prepaid/unregistered SIMs or MVNOs frequently return `not_available`.
- **Evidence origin, freshness, trust boundary:** Mobile Network Operator subscriber KYC database queried via GSMA Open Gateway / CAMARA API (typically via an aggregator or telco gateway) with OAuth 3-legged subscriber consent. Freshness depends on telco record updates and SIM-swap/recycled-number timing (`B03` dependency).
- **Required data:** At Day: the user's already-mandatory verified mobile number (`D-004`) + `ageThreshold=18` + OAuth consent token. At MNO/aggregator: MSISDN, subscriber KYC profile/DOB on file at the telco.
- **Documents/DOB/biometrics in flow:** **Zero new documents/DOB/biometrics collected by Day**; **upstream telco SIM onboarding** in many jurisdictions originally collected government ID and DOB (or credit checks for postpaid contracts).
- **Coverage, accessibility, error risks:** Good accessibility (no camera, no card, no document upload at verification time). However, high `not_available` rate for prepaid/MVNO/young-adult family lines creates substantial false-rejection friction if no fallback exists; false acceptance occurs on parent-owned family SIMs.
- **Prerequisites:** Launch region (`D-015`) where major carriers expose CAMARA `kyc-age-verification` in production; subscriber consent flow; verified phone number (`D-004`/`B03`).
- **Complexity, outages, exit:** Moderate REST/OAuth integration via an Open Gateway aggregator; standardized CAMARA OpenAPI reduces single-aggregator lock-in, though carrier coverage varies per market; telco gateway timeouts/maintenance require graceful `PROVIDER_UNAVAILABLE` handling.
- **Pricing:** **No public flat-rate pricing** in CAMARA specs; commercial per-API-call fees set by MNOs/aggregators (unknown until launch country and aggregator quotes are obtained; requires `G-07`).
- **Compatibility & approvals needed:** Reuses `D-004` mobile number with zero Day-side DOB/document collection, **but** blocked by `D-015` (carrier availability unknown), weak family-plan binding (`G-04` risk acceptance needed), and `G-07` spending approval.

#### Candidate D: Open Banking Age Attribute Check
- **Establishes:** Bank-verified confirmation that the authenticated bank-account holder is 18+ (typically a binary attribute via an accredited Open Banking / bank-eID provider such as UK Open Banking attribute providers or Nordic BankID/FTN/MitID).
- **Does not establish:** Does not return exact age (unless a separate attribute is requested/supported) and relies on bank account control (though bank SCA strongly binds the user to the account).
- **Evidence origin, freshness, trust boundary:** Regulated bank / financial institution acting as attribute provider after Strong Customer Authentication (SCA). High freshness and strong KYC origin.
- **Required data:** At Day: OAuth/OIDC authorization redirect + binary `over_18` assertion + opaque verification reference. At bank/intermediary: user banking credentials (never seen by Day) and bank-held legal identity/DOB.
- **Documents/DOB/biometrics in flow:** **Zero at Day**; **yes upstream** (banks collect government ID and DOB during KYC onboarding; user's bank app may use device biometrics locally for SCA, outside Day's app).
- **Coverage, accessibility, error risks:** Recognized by Ofcom as capable of being highly effective. **Excludes unbanked users** and users in countries without Open Banking age-attribute APIs (high fairness/inclusion barrier if used alone). Some banks issue youth accounts (e.g., age 11–17), so the provider must explicitly return an `18+` age attribute rather than mere "has a bank account".
- **Prerequisites:** Launch region (`D-015`) with Open Banking / bank-eID age-attribute infrastructure (e.g., UK, EU/Nordics).
- **Complexity, outages, exit:** Moderate OAuth/OIDC redirect flow via an accredited aggregator; bank maintenance windows cause intermittent downtime.
- **Pricing:** Commercial aggregator per-check pricing (unpublished public flat rate; quote-based; `G-07` required).
- **Compatibility & approvals needed:** Strong accuracy without Day handling DOB/IDs, **but** excludes unbanked adults, depends on `D-015`, and requires `G-04` + `G-07` approval.

#### Candidate E: Credit Card 0-Value Authorization Check
- **Establishes:** Possession/control of an active credit card (micro-authorization immediately voided, e.g., £0.30 / \$0.33 or \$0 auth where supported). In jurisdictions where primary credit cards are legally restricted to 18+ (e.g., UK per Ofcom HEAA guidance), acts as an 18+ proxy.
- **Does not establish:** Does **not** prove 18+ in regions or card products allowing authorized-user / supplementary / family cards for minors, or if a minor enters a parent's card details (unless 3DS/cardholder checks deter casual sharing). Debit cards do **not** establish 18+.
- **Evidence origin, freshness, trust boundary:** Payment processor + card network + issuing bank authorization.
- **Required data:** At Day: hosted processor token / `over_18` pass-fail result (Day must not store PAN/CVV). At processor: **card number (PAN), expiry, CVV, cardholder name, billing address/postal code**.
- **Documents/DOB/biometrics in flow:** **No biometrics**; **no ID document upload at checkout**, though issuer KYC used ID/DOB when issuing the card. Collects financial cardholder PII at the payment processor.
- **Coverage, accessibility, error risks:** Excludes unbanked, credit-invisible, and debit-only adults (disproportionately impacting 18–24 young adults — a key demographic for Day). Low circumvention resistance against minors borrowing a parent's card unless paired with 3DS.
- **Prerequisites:** Merchant/processor onboarding (note: Day's MVP explicitly excludes ticket sales/payments under `D-006`, so adding a payment processor solely for age checks adds PCI/compliance overhead).
- **Complexity, outages, exit:** Low-to-moderate hosted SDK/WebView integration; easy to swap payment processors.
- **Pricing:** Processor authorization/fraud-check fees (typically ~\$0.05–\$0.35+ per check or gateway monthly fees; exact verification-only pricing varies by processor and merchant region; `G-07` required).
- **Compatibility & approvals needed:** **Poor standalone fit**: excludes debit-only/unbanked young adults, adds financial/billing collection (`G-02`/`G-06` review), and requires `G-04`/`G-07` approval.

#### Candidate F: Authoritative Database / Credit-Bureau Lookup (e.g., Stripe Identity ID Number Check)
- **Establishes:** Match between user-entered legal name, DOB, address, and national ID/SSN against government/credit-bureau databases; confirms age >= 18 from matched DOB.
- **Does not establish:** Does not by itself prove the user entering the details is the named person (vulnerable to knowledge-based impersonation using leaked/family PII without secondary checks).
- **Evidence origin, freshness, trust boundary:** Commercial data brokers / credit bureaus / government registries via vendor API.
- **Required data:** **Requires collecting full legal name, exact DOB, and SSN/national ID number (plus often address)** from the user and transmitting them to the vendor.
- **Documents/DOB/biometrics in flow:** **No biometrics or document images**, **but explicitly collects DOB and national ID/SSN** in the verification flow.
- **Coverage, accessibility, error risks:** High false-rejection rate for 18–22-year-olds ("thin credit file"), immigrants, and recent movers; regional lock-in (e.g., Stripe Identity ID Number lookup is **US SSN only** per Stripe pricing/docs).
- **Prerequisites:** Launch region with matching database coverage (`D-015`).
- **Pricing:** Stripe Identity publishes **\$0.50 per completed ID-number lookup** (first 50 free; custom >2,000/month). Other bureaus use custom contracts (`G-07`).
- **Compatibility & approvals needed:** **Conflicts with `D-005` / `G-02`** (requires collecting DOB and national ID/SSN) and fails without a launch region (`D-015`). Requires explicit `G-02`, `G-04`, and `G-07` approvals.

#### Disqualified / Comparison Reference G: Document Upload (No Selfie) & Biometric Facial Checks (Stripe / Yoti)
- **G2 (Document + Selfie / Facial Age Estimation):**
  - *Facts:* Stripe Identity Document + Selfie costs **\$1.50 per completed check** (first 50 free) and performs live biometric face-geometry matching against the ID photo. Yoti Facial Age Estimation analyzes a live selfie to estimate age and claims immediate image deletion without facial recognition.
  - *Compatibility:* **Disqualified by `D-005` and `G-02`**, which prohibit face recognition, face verification, biometric onboarding, and profile/selfie photo capture anywhere in onboarding, regardless of vendor deletion claims.
- **G1 (Document Upload without Selfie):**
  - *Facts:* Avoids facial biometrics, but captures/transmits government ID documents and extracts full legal name, DOB, and document number at the processor.
  - *Compatibility:* **Conflicts with `D-005` / `G-02`** (unapproved document and DOB processing) and suffers weak user-to-document binding without a selfie or eID signature.

### 3.3 Why an explicit human choice is required before B04/B05

Because **zero** existing options simultaneously satisfy `(1) 18+ proof stronger than OTP/self-report`, `(2) zero biometrics`, `(3) zero document/DOB/credit-card/extra-PII processing even at upstream issuers or processors`, `(4) global region-agnostic availability`, and `(5) zero spend`:

- **Recommended resolution path:** Human selects a launch region (`D-015`), approves `M-CASCADE` (`G-04` + `G-07`) confirming that **upstream** issuer-held KYC/eID/telco/bank records are acceptable so long as **Day itself** receives and stores only minimal non-biometric threshold assertions (no DOB, no ID documents, no selfies).
- **Alternative human paths (if `M-CASCADE` rails are unavailable in the chosen region):** Explicitly approve either (a) processor-tokenized document-only / database lookup under `G-02`/`G-04`/`G-07` with strict non-retention at Day, or (b) revisit `D-002`/`D-005` under `G-01`/`G-02`.

---

## 4. Proposed public-age model and field/access matrix

### 4.1 Separation of adulthood assurance and exact public age

A boolean or ZKP result such as `over_18 = true` proves only that the user met the 18+ threshold at check time; it **must never** be misrepresented as proof of an exact age (e.g., displaying "26" as verified). Conversely, `D-003` requires public profile attributes to be **name and age only** (no age bands like "25–34", no birth year, no DOB, and no "verified adult" badge).

### 4.2 Comparison of minimal public-age provenance models (`D-021`)

| Model | Provenance & update mechanism | Private data required at Day | Accuracy / aging / conflict handling | Honest UI claim | Compatibility with current rules |
| --- | --- | --- | --- | --- | --- |
| **P1 (Recommended): Self-declared integer `>= 18` + periodic user confirmation** | User enters integer age (`18..120`) during onboarding and may update it in profile settings; Day prompts for annual confirmation using private `age_confirmed_at`. | **Zero DOB.** Only public `declared_age` + private `age_confirmed_at`. | **Cannot auto-increment on exact birthday without DOB** (up to ~364 days drift if user ignores reminder). Rejects input `< 18`. If assurance fails underage (`DOES_NOT_MEET_AGE`), access is blocked and profile is hidden regardless of `declared_age`. | Displays `"Name, Age"` neutrally with **no** "verified" badge; privacy/onboarding copy states age is user-provided and 18+ eligibility is checked separately. | **Fully compatible with `D-003` and `D-005` (no DOB).** Requires `D-021` approval of self-declared integer + annual prompt. |
| **P2: Derived from private DOB stored at Day** | User or assurance supplies exact DOB; backend derives integer age dynamically on read. | **Requires storing private `date_of_birth`** (and user/reference timezone for midnight rollover). | Always exact on birthdays; automatically flags contradictions against `18+` threshold. | Displays exact age (still no verified badge unless `G-06` approves). | **Incompatible with `D-005` / `G-02`** unless human explicitly approves storing private DOB. |
| **P3: Issuer-disclosed `age_in_years` (ZKP / mDoc selective disclosure)** | Wallet selectively discloses `age_in_years` (without DOB) at assurance time; user re-presents wallet annually or on prompt. | No DOB stored; stores `age_as_of_date` + attested integer (still goes stale between re-presentations). | Accurate at check time; drifts up to 1 year until next wallet re-presentation; fails if wallet/issuer does not support `age_in_years` (EC AV Blueprint defaults to boolean `over_18` only). | Could state `"Age from wallet as of <month/year>"` only if separately approved, else plain `"Name, Age"`. | **Blocked** by wallet availability (`D-015`) and EC Blueprint boolean-only minimal profile (`is_over_18` vs `age_in_years` increases correlation surface). |

**Why exact-age maintenance is impossible without DOB:** Without storing at least birth month and year (which approximates DOB and narrows re-identification), the backend has no calendar anchor for when a user's age changes. Account creation anniversary or January 1 rollovers produce up to 364 days of inaccuracy. Therefore, under the strict no-DOB rule, **Option P1** (user-entered integer + annual confirmation prompt + strict separation from 18+ gate) is the minimum honest design.

### 4.3 Proposed field / access matrix (no schema or wire fields implemented here)

> **Privacy note:** Even pseudonymous provider reference IDs and boolean `eligible` states are **personal data** tied to a user account; they reveal eligibility status, method used, and timing, and must never leak into public endpoints, analytics, or unredacted logs.

| Field (conceptual) | Status | Purpose | Source | Classification | Readers | Proposed retention need | Deletion consequences |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `user_id` | Existing baseline | Internal stable account key | Server UUID | **Private** (never displayed profile trait per `D-003`) | Backend auth/domain | Account lifetime (`D-019`) | Cascading account/participation removal per `D-019` |
| `display_name` | Existing approved (`D-003`) | Public companion name | User / sanitized auth claim | **Public** (for eligible active users) | Authenticated viewers / plan summary & members (`D-013`) | Account lifetime | Removed/anonymized on account deletion |
| `google_sub` / `verified_phone` | Existing approved private (`D-003`, `D-004`, `B03`) | Auth & mandatory phone access | Google OIDC / B03 OTP | **Private** | Auth service / B03 only | Account lifetime (`D-019`/`D-022`) | Unlinked/erased on deletion; recycled phone rules in `B03` |
| `declared_age` | **Proposed (`P1`, `D-021`)** | Public integer age (`18..120`) | User input (validated `>= 18`) | **Public** (only when user account is active & `ELIGIBLE`) | Same readers as `display_name`; hidden if user is not `ELIGIBLE` | Account lifetime while active | Cleared/anonymized on account deletion |
| `age_confirmed_at` | **Proposed (`P1`, `D-021`)** | Trigger annual age-update prompt without storing DOB | Server UTC clock on age set/confirm | **Private** | Backend profile/prompt logic & user self-view | Account lifetime | Deleted with account |
| `eligibility_status` | **Proposed (`D-020`)** | Gate plan creation, join requests, and companion access | Eligibility state machine | **Private** (never exposed to peers; self sees own state only) | Auth/eligibility guard, user self-view | Account lifetime + audit window (`D-019`) | Reset/deleted with account; blocks re-use |
| `eligibility_method_ref` | **Proposed (`D-020`)** | Know which rail succeeded (e.g., `zkp_eudi`, `mno_camara`) for recheck/support | Server on assurance completion | **Private** | Backend eligibility service, restricted support | While active/audit window (`D-019`) | Deleted with account |
| `eligibility_checked_at` | **Proposed (`D-020`)** | Auditability, cooldown enforcement, staleness check | Server UTC clock | **Private** | Backend eligibility service, restricted support | While active/audit window | Deleted with account |
| `eligibility_expires_at` | **Proposed (`D-020`)** | Optional recheck boundary if rail/policy requires renewal | Server policy calculation | **Private** | Backend eligibility service | While active | Deleted with account |
| `assurance_receipt_ref` | **Proposed (`D-020`)** | Opaque one-way hash / vendor correlation token for idempotency & dispute lookup (NO raw evidence, NO DOB, NO ID numbers) | Keyed hash of provider session/assertion ID | **Private** | Backend eligibility/webhook handler & security audit | Bounded audit/dispute TTL (`D-019`), shorter than account if possible | Deleted at TTL expiry or account deletion; vendor callback replay becomes impossible |
| `underage_cooldown_until` | **Proposed (`D-020` / `G-05`)** | Bounded retry cooldown after `DOES_NOT_MEET_AGE` without permanent ban | Server policy calculation | **Private** | Backend eligibility service | Until cooldown expires or deletion (`D-019`) | Requires `D-019` / `G-05` policy on whether re-registration with same phone/Google is rate-limited |

**Minimum necessary record recommendation:** Store **only** `eligibility_status`, `eligibility_method_ref`, `eligibility_checked_at`, optional `eligibility_expires_at`, and a short-lived keyed digest `assurance_receipt_ref` (plus `declared_age` and `age_confirmed_at` for `P1`). **Do not store raw provider payloads, ZKP transcripts, MNO match scores, card metadata, IP addresses, or DOB.**

---

## 5. Proposed eligibility lifecycle and edge cases

### 5.1 Proposed states (design concepts, not approved API enums)

1. `NOT_EVALUATED` — User authenticated (and phone-verified per `B03`), has not started assurance.
2. `EVALUATION_IN_PROGRESS` — Assurance session initiated with an external rail; awaiting callback/presentation.
3. `ELIGIBLE` — Current approved non-biometric method returned valid 18+ confirmation.
4. `UNABLE_TO_DETERMINE` — Method completed without conclusive 18+ result (e.g., MNO `not_available`, unsupported eID, inconclusive check).
5. `DOES_NOT_MEET_AGE` — Authoritative signal indicated user is under 18 (e.g., MNO `ageCheck: false`, `SUPERVISED` under 18, or wallet under-18 proof).
6. `RECHECK_NEEDED` — Prior `ELIGIBLE` evidence expired, was revoked, or was invalidated by a `B03` account-change/recycled-number event.
7. `PROVIDER_UNAVAILABLE_OR_DISPUTED` — External rail timed out/errored, returned conflicting asynchronous results, or user submitted a correction/review request.

### 5.2 Transition table

| From -> To | Initiating actor / event | Evidence needed | Permitted access (before/after) | User message (plain language) | Recovery route | Unresolved decision |
| --- | --- | --- | --- | --- | --- | --- |
| `NOT_EVALUATED` -> `EVALUATION_IN_PROGRESS` | Authenticated phone-verified user starts check | Valid session + user consent to method | Auth/own profile setup only; no public plans/requests -> same | "Checking your 18+ eligibility. This usually takes a moment." | Cancel/return to method selection | `D-020` method; `D-022` B03 onboarding order |
| `EVALUATION_IN_PROGRESS` -> `ELIGIBLE` | Provider/wallet callback or verifier response | Valid signature/nonce + `over_18=true` matching session | No product access -> Full MVP product access (browse/create/join plans) | "You're eligible to use Day." (no "verified adult" badge) | N/A | `D-020`; `D-021` requires `declared_age` set |
| `EVALUATION_IN_PROGRESS` -> `UNABLE_TO_DETERMINE` | Provider returns `not_available` or user lacks rail prerequisites | Provider status or unsupported device/region signal | No product access -> Restricted (cannot host/join); private drafts hidden | "We couldn't confirm 18+ eligibility with this option." | Try secondary non-biometric rail (if configured) or open support review | `D-020` fallback rail; `D-015` region |
| `EVALUATION_IN_PROGRESS` -> `DOES_NOT_MEET_AGE` | Provider/wallet explicitly indicates `< 18` | Valid signed/authenticated under-18 signal | No product access -> Restricted (no public profile, no plan creation/join) | "Day is only available to people 18 and older." | Bounded retry cooldown / appeal entry if erroneous (`G-05`), or return on/after 18th birthday | `G-05` cooldown/appeal policy; `D-019` retention of under-18 account |
| `EVALUATION_IN_PROGRESS` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Timeout, 5xx outage, or conflicting duplicate callback | Timeout / network error / mismatched duplicate outcome | No product access -> Restricted | "The check service is temporarily unavailable. Nothing was charged or saved." | Retry without penalty (non-timed) or choose fallback rail | `D-020` retry limits & fallback |
| `ELIGIBLE` -> `RECHECK_NEEDED` | Expiry reached (`eligibility_expires_at`), issuer revocation, or `B03` phone-change/recycled-number event | Server clock >= expiry, revocation notice, or `B03` security trigger | Full access -> **Read-only existing history or paused writes** (cannot host new plans or send new join requests) | "Please confirm your 18+ eligibility again to keep posting or joining plans." | Re-run non-biometric check | `D-020` recheck TTL & existing-plan handling; `D-022` B03 triggers |
| `ELIGIBLE` -> `PROVIDER_UNAVAILABLE_OR_DISPUTED` | User disputes result or security detects contradictory evidence | User support dispute submission or conflicting callback | Full access -> Paused new mutations while disputed (subject to `G-05` / `D-018`) | "Your eligibility check is under review." | Support review queue (`D-018`) / fresh re-verification | `D-018` moderation/appeal SLA; `G-05` restriction rules |
| `RECHECK_NEEDED` / `UNABLE_TO_DETERMINE` / `PROVIDER_UNAVAILABLE_OR_DISPUTED` -> `ELIGIBLE` | User completes fallback or fresh check, or support resolves dispute | Fresh valid `over_18=true` assertion or approved human-review override | Restricted/paused -> Full MVP access restored | "Eligibility confirmed. You can continue using Day." | N/A | `D-018` support override audit rules |
| `DOES_NOT_MEET_AGE` -> `EVALUATION_IN_PROGRESS` | Cooldown expires (e.g., user turns 18) or approved appeal unlocked | Cooldown elapsed (`evaluated_at >= cooldown_until`) or review ticket unlocked | Restricted -> Evaluation in progress | "You can try the eligibility check again." | Complete approved non-biometric check | `G-05` cooldown length; `D-019` minor data retention |

### 5.3 Edge-case and threat/privacy analysis

1. **Underage attempts & turning 18:** Do **not** impose permanent lifetime bans or store a minor's DOB to compute their 18th birthday (`D-005` / `G-05`). Instead, apply a bounded retry cooldown (or account deletion option under `D-019`), block all public profile visibility and plan/join mutations while `DOES_NOT_MEET_AGE`, and allow re-evaluation once the cooldown passes or a support appeal unlocks the flow.
2. **Unsupported users, regions, devices, or evidence:** Users on prepaid/family SIMs, without credit cards/banks, or without eIDs land in `UNABLE_TO_DETERMINE`—**never** `DOES_NOT_MEET_AGE`—and must be offered an accessible non-biometric fallback or review path rather than silent lockouts.
3. **False rejection, inconclusive evidence, and correction/appeal:** `UNABLE_TO_DETERMINE` and disputed `DOES_NOT_MEET_AGE` results must expose an explicit non-automated appeal/correction entry point (`D-018`). Support agents must see only `review_case_ref`, `eligibility_status`, and method/error category—never raw third-party documents or phone numbers unless separately authorized.
4. **Accessibility barriers & unavailable primary method:** Users unable to use NFC eID wallets or mobile carrier OAuth must have an alternative non-biometric route or support-assisted review (`D-018`) without time-pressured countdowns.
5. **Provider outage, timeout, duplicate/delayed/conflicting responses:** Enforce server-issued single-use cryptographic nonces/state tokens per evaluation attempt. Ignore stale/duplicate callbacks once an attempt terminates (`APPLIED`/`REJECTED` idempotency); if two valid callbacks for different sessions conflict (`true` vs `false`), transition to `PROVIDER_UNAVAILABLE_OR_DISPUTED` and require fresh evaluation rather than silently trusting the optimistic outcome.
6. **Evidence reuse, account sharing, impersonation, tampering:** Never accept client-side boolean results (`device is untrusted` per `privacy-and-security.md`). Verify ZKP/OIDC/webhook signatures and challenge nonces strictly on the Day backend, bind the assurance session to the authenticated Day `user_id` and `sid`, and track one-time `assurance_receipt_ref` digests to reject replay of the same provider receipt across multiple Day accounts. Note clearly that **no remote non-biometric check stops physical device handoff after verification**; MNO checks also cannot detect family-plan SIM sharing.
7. **Stale/revoked evidence & previously admitted users:** If a user's `ELIGIBLE` status expires (`RECHECK_NEEDED`) or is revoked while they have active upcoming plans or approved seats, **do not silently mutate B01 plan state or evict companions automatically without policy**: block **new** plan creation/join requests immediately, keep existing read-only history clear, and define under `D-020`/`D-018` whether upcoming hosted plans remain open or require host cancellation/admin disablement (connecting to `D-019` disabled-host handling).
8. **Declared public-age changes or contradictions (`P1`):** Validate `declared_age` as integer `18..120` (reject `< 18` with `422` validation error, without triggering an underage penalty if it was a typo, or require confirmation). If an assurance method ever returns an under-18 signal while `declared_age >= 18`, the assurance result overrides access (`DOES_NOT_MEET_AGE`) and hides the public profile.
9. **Sign-out, new device, account recovery, recycled phone numbers (`B03` dependencies):**
   - Sign-out / new device: `ELIGIBLE` attaches to the Day `user_id` server-side; signing in on a new device does **not** require re-running assurance unless `B03` flags an unrecognized-account-recovery risk.
   - Phone change or recycled phone number (`D-022`): If `eligibility_method_ref` was MNO/CAMARA tied to the old number, changing the verified mobile number **must** transition `ELIGIBLE -> RECHECK_NEEDED` (for MNO-backed users) so a new person claiming/recycling a number cannot inherit MNO-derived eligibility. No automatic account merging is allowed (`D-022`).
10. **Sensitive data in logs, analytics, support tickets, callbacks:** Redact `phone_number`, `google_sub`, provider tokens, ZKP proofs, card tokens, and exact error payloads from structured application logs, crash reports, and analytics. Analytics may record only aggregate counts by state/error code (`privacy-and-security.md`).
11. **Retention/deletion & provider removal (`D-019`):** Account deletion must erase Day-held eligibility metadata and request/revoke any vendor-held session token where the provider supports deletion webhooks; exact retention windows (e.g., 30–90 day dispute digest TTL) remain unapproved proposals under `D-019`.

---

## 6. Frontend and accessibility handoff

> **Scope guard:** This section defines **design-time UI state requirements only** for future Android/Compose work. It creates no Compose screens, strings, or API contracts, and marks any flow involving DOB/document upload, selfie capture, or a "verified adult" badge as **incompatible with current scope**.

### 6.1 Screen / state inventory

| Screen / State | Visible data | User actions | Next state | Sensitive data excluded | Outstanding policy dependencies |
| --- | --- | --- | --- | --- | --- |
| **S-PRE: Purpose & privacy explanation** | Plain explanation of why Day checks 18+ eligibility, which non-biometric options exist in region, and what Day does *not* collect (no selfie, no public phone/ID). | "Continue with [Method]", "Learn how data is handled", "Not now / Sign out" | `EVALUATION_IN_PROGRESS` (or stay `NOT_EVALUATED`) | No raw method tokens, no phone numbers of others, no DOB/document prompts. | `D-020` approved methods; `D-015` region |
| **S-PROG: Evaluation in progress** | Non-blocking progress indicator, current step text, option to cancel back safely. | "Cancel check" | `ELIGIBLE`, `UNABLE_TO_DETERMINE`, `DOES_NOT_MEET_AGE`, or `PROVIDER_UNAVAILABLE_OR_DISPUTED` | No provider session secrets or callback URLs in UI state (`android.md`). | `D-020` |
| **S-ELIG: Eligible result & public-age setup** | Confirmation message; prompt to enter/confirm public integer `Age` (`18+`) alongside `Name`. | Enter/confirm integer age -> "Save & continue" | Home / Discovery (`ELIGIBLE`) | No "verified adult" badge; no birth year/DOB field. | `D-021` (`P1` vs `P2`) |
| **S-UNABLE: Unable to determine / unsupported** | Clear neutral message explaining the check could not confirm eligibility (distinct from underage), plus available alternative method or support link. | "Try another method", "Request review", "Back" | `EVALUATION_IN_PROGRESS` or `S-REVIEW` | No internal vendor codes or subscriber match scores. | `D-020` fallback rail; `D-018` review |
| **S-UNAVAIL: Provider unavailable / disputed** | Clear outage/retry message stating no data was saved or charged; option to retry later without countdown penalty. | "Try again", "Use another option", "Request review" | `EVALUATION_IN_PROGRESS` or `S-REVIEW` | No stack traces, HTTP codes, or provider endpoint URLs. | `D-020` |
| **S-UNDERAGE: Restricted access (under 18)** | Plain statement that Day is for adults 18+, current restriction notice, and appeal/review link if believed inaccurate. | "Request review", "Delete account" (when `D-019` exists), "Sign out" | `S-REVIEW` or signed out | No permanent ban threats, no fraud score, no public profile exposure. | `G-05`, `D-018`, `D-019` |
| **S-REVIEW: Correction / review entry point** | Case reference ID (if submitted), plain instructions on what support can review, expected response notice. | Submit non-PII dispute note -> "Done" | `PROVIDER_UNAVAILABLE_OR_DISPUTED` | Explicitly instruct users **not** to paste ID numbers, DOB, or ID photos into free text. | `D-018`, `D-019` |
| **S-AGE-EDIT: Public-age presentation & annual update** | Public profile preview showing **`Name, Age` only**; edit field for integer age (`18..120`) + optional annual confirmation prompt. | Edit age, confirm current age | Updated profile view | No photo slot, no verified badge, no DOB/birth year, no phone/Google ID. | `D-021` (`P1`) |
| **S-RECHECK: Recheck needed notice** | Banner explaining why reconfirmation is needed (e.g., expired check or updated phone number) and that new plan creation/joins are paused. | "Reconfirm eligibility", "View past plans (read-only)" | `EVALUATION_IN_PROGRESS` | No old provider receipt details. | `D-020`, `D-022` (`B03`) |

### 6.2 Accessibility & inclusivity requirements

- **Plain language:** Avoid legal/cryptographic jargon ("ZKP", "CAMARA", "KYC"); explain clearly what the user is confirming and why.
- **Screen-reader support (TalkBack):** Semantic headings, explicit `contentDescription` / state announcements (`LiveRegion` for `S-PROG` completion/error transitions), and clear error descriptions linked to inputs (`declared_age`).
- **Visual & motor targets:** Minimum **4.5:1** contrast for normal text and **3:1** for UI controls/icons; minimum **48dp × 48dp** touch targets; full support for Android **large-text / font scaling** without truncation; logical keyboard/switch-access focus order.
- **No color-only status:** Every state (`ELIGIBLE`, `RECHECK_NEEDED`, `UNABLE_TO_DETERMINE`, `DOES_NOT_MEET_AGE`) must pair icons/badges with explicit text labels (and never render a "verified adult" badge).
- **Non-timed recovery:** Do not auto-dismiss error/recovery screens or enforce short countdown timers during accessibility-assisted retries.

### 6.3 Downstream task boundaries

- **B03 (Auth/Phone/Linking):** Owns Google/OTP login sequencing, when mandatory phone verification runs relative to B02 eligibility, session revocation on `DOES_NOT_MEET_AGE`, and recycled-number/phone-change triggers to `RECHECK_NEEDED`.
- **B04 (OpenAPI) & B05 (Database):** Own concrete API endpoints, error schemas, and tables/columns once human decisions resolve `D-020` and `D-021`.

---

## 7. Proposed future acceptance scenarios (not executed tests)

> These scenarios define future acceptance coverage for B04/B05/implementation once `D-020`/`D-021` are decided. **None of these tests have been executed here.**

| Scenario ID | Scenario | Expected outcome | Unresolved dependencies |
| --- | --- | --- | --- |
| `B02-ACC-01` | Newly authenticated, phone-verified user has `NOT_EVALUATED` status and tries to create or join a plan. | Blocked (`403`/eligibility gate); directed to `S-PRE`. No public profile shown. | `D-020`, `D-022`, `B04` |
| `B02-ACC-02` | Client submits forged `eligible=true` JSON or self-declared `age=25` without passing approved assurance. | Server ignores/rejects client eligibility claim; user remains `NOT_EVALUATED` and cannot bypass gate. | `D-020` |
| `B02-ACC-03` | User completes approved ZKP/non-biometric rail with valid signed `over_18=true` and matching single-use nonce. | Transitions to `ELIGIBLE`; stores only status/method/timestamps/hashed receipt; zero DOB/ID stored. | `D-020`, `D-015`, `B05` |
| `B02-ACC-04` | Replay of same `assurance_receipt_ref` or expired nonce on a second Day account. | Second attempt rejected (`PROVIDER_UNAVAILABLE_OR_DISPUTED` or rejected); receipt cannot grant eligibility to two accounts. | `D-020`, `B05` |
| `B02-ACC-05` | MNO returns `not_available` (prepaid/family SIM) or device lacks eID wallet. | Transitions to `UNABLE_TO_DETERMINE` (not `DOES_NOT_MEET_AGE`); offers configured fallback rail or `S-REVIEW`. | `D-020`, `D-015`, `D-018` |
| `B02-ACC-06` | Provider times out or returns conflicting callbacks (`true` then `false`) for one user. | Lands in `PROVIDER_UNAVAILABLE_OR_DISPUTED`; non-timed retry offered; no partial `ELIGIBLE` grant. | `D-020` |
| `B02-ACC-07` | Authoritative signal indicates `< 18` even though user entered `declared_age=21`. | Transitions to `DOES_NOT_MEET_AGE`; public profile hidden; plan actions blocked; bounded cooldown/appeal path shown. | `D-020`, `G-05`, `D-018`, `D-019` |
| `B02-ACC-08` | User eligible under MNO changes their verified mobile number (`B03` flow). | Transitions `ELIGIBLE -> RECHECK_NEEDED`; new plan/join mutations blocked until reconfirmed; no auto-merge. | `D-020`, `D-022` (`B03`) |
| `B02-ACC-09` | Eligible user sets `declared_age=27` (`P1`); another user views their public profile/plan summary. | Viewer sees **name and `27` only**—no "verified" badge, no DOB, no birth year, no phone/Google/eligibility method. | `D-021`, `G-06`, `B04` |
| `B02-ACC-10` | Eligible user attempts to set `declared_age=17` or `0` or `"abc"`. | Rejected with validation error; no raw personal data logged. | `D-021`, `D-002` |
| `B02-ACC-11` | `age_confirmed_at` exceeds 365 days on active account (`P1`). | Non-blocking prompt asks user to confirm/update public age on next visit; does not fake auto-birthday increment. | `D-021` |
| `B02-ACC-12` | TalkBack user navigates `S-PRE` -> `S-UNABLE` -> `S-REVIEW`. | Focus moves logically; states announced via live region without color-only cues, timeouts, or PII prompts. | `D-020`, `D-018` |

---

## 8. Explicit human decision table

| Decision ID & Question | Recommended choice & alternatives | Data / privacy / access / cost consequences | Conflicting or changed requirement, if any | Work unblocked by approval | Work that remains blocked |
| --- | --- | --- | --- | --- | --- |
| **`D-015` Launch Region Selection:** Which initial country/jurisdiction(s) will Day launch in? | **Recommended:** Select one primary launch country/region before finalizing `D-020` vendors.<br>**Alternatives:** Defer launch region and build an abstract adapter only (still blocks vendor selection and live verification). | Determines which non-biometric rails exist (EU AV Blueprint/EUDI, UK Open Banking/MNO, etc.), legal age-assurance mandates, and per-check vendor tariffs. | None (`D-015` is already Deferred awaiting decision). | Unblocks concrete regional MNO/eID/Open Banking vendor quoting (`D-020`) and catalog licensing (`D-015`). | Vendor contracts/spending (`G-07`), production deployment (`G-10`). |
| **`D-020` Adulthood Assurance Method (`G-04`, `G-07`):** Which non-biometric method(s) are approved, and is upstream issuer KYC/document onboarding acceptable when Day receives zero raw documents/DOB? | **Recommended (`M-CASCADE`):** Regional ZKP Digital ID primary (where available) + MNO/CAMARA `kyc-age-verification` + Open Banking / Credit Card fallback (once `D-015` & quotes exist).<br>**Alternatives:**<br>1. Processor-tokenized document-only / DB lookup (`\$0.50`/US SSN or custom doc-only) with zero Day retention.<br>2. Revisit `D-002` (weaker gate) or `D-005` (non-recognizing facial age estimation). | **M-CASCADE:** Zero Day DOB/ID collection; relies on upstream issuer/telco/bank KYC; MNO carries family-SIM risk; credit card excludes unbanked; **paid per-check vendor fees (`G-07`)**.<br>**Alt 1:** Transmits DOB/ID/SSN to processor; thin-file rejections.<br>**Alt 2:** Weakens 18+ proof or drops no-biometric rule. | **M-CASCADE** preserves `D-002`/`D-005` at Day boundary if human accepts upstream issuer KYC.<br>**Alt 1** requires `G-02` override for DOB/document transit.<br>**Alt 2** requires `G-01` or `G-02` override. | Unblocks finalizing `B04` eligibility endpoints, `B05` eligibility table design, and Android `S-PRE`–`S-RECHECK` UX flows (subject to `B03` and `G-07` quotes before live integration). | Live provider integration/spending until concrete vendor/pricing approved under `G-07`; `B03` auth/phone linking (`D-022`). |
| **`D-021` Public-Age Provenance & Maintenance (`G-02`, `G-06`):** How is public `age` sourced and updated while keeping `name + age` only? | **Recommended (`P1`):** Self-declared integer (`18..120`) + annual user confirmation prompt (`age_confirmed_at`), decoupled from 18+ gate, no verified badge.<br>**Alternatives:**<br>1. `P2`: Store private DOB at Day and auto-compute age.<br>2. `P3`: Wallet-disclosed `age_in_years` (where supported). | **`P1`:** Zero DOB stored; up to ~364-day drift if user skips update; honest unverified display.<br>**`P2`:** Exact birthdays; adds sensitive private DOB storage (`G-02`).<br>**`P3`:** Higher wallet correlation; limited issuer support. | **`P1`** preserves `D-003` & `D-005`.<br>**`P2`** requires `G-02` approval to collect/store DOB. | Unblocks `B04` public-profile wire shapes and `B05` `users` column design for `age` (alongside `D-020`/`D-022`). | `B04`/`B05` full identity completion still waits for `B03` (`D-022`) and `D-020`. |
| **`D-018` / `D-019` / `G-05` Lifecycle Rules:** What cooldown applies after `DOES_NOT_MEET_AGE`, what review/appeal workflow covers `UNABLE_TO_DETERMINE`, and how long are `assurance_receipt_ref` digests retained? | **Recommended:** Bounded retry cooldown (e.g., 24h–30d for errors vs under-18 pending review, no permanent ban); manual non-PII support review queue; 30–90 day TTL for `assurance_receipt_ref` digests and deletion on account removal. | Prevents permanent lockouts from false rejections while limiting automated tampering; bounds privacy footprint of digests. | None (already Deferred at `D-018`/`D-019`; gated at `G-05`). | Unblocks appeal endpoint/state rules in `B04` and retention TTL jobs in `B05`. | Live moderation tooling and legal retention finalization prior to public launch. |

---

## 9. Research sources and verification record

All external primary sources were queried on **2026-11-26**; no accounts, API keys, or live tests were executed.

| Source (Primary URL) | Access date | Claims supported | Limitations / Vendor vs Independent distinction |
| --- | --- | --- | --- |
| **Google Play Age Signals Overview / Use / Request / API Reference** (`https://developer.android.com/google/play/age-signals/overview`, `.../use`, `.../request`, `https://developer.android.com/reference/com/google/android/play/agesignals/package-summary`) | 2026-11-26 | Beta Android SDK (`API 23+`); free API; active only in specific regulated jurisdictions (e.g., Texas, Utah, Louisiana); `userStatus` includes `VERIFIED`, `SUPERVISED`, `DECLARED`, `UNKNOWN`; strictly prohibits advertising/profiling/analytics/repurposing outside compliance. | Vendor/platform specification; beta status subject to change; does not cover unregulated countries. |
| **Google Account Help — Update your account to meet age requirements** (`https://support.google.com/accounts/answer/1333913`) | 2026-11-26 | Confirms Google's own upstream age verification uses **government ID upload, credit card authorization, or region-dependent selfie/facial estimation**, and warns of account disablement/deletion if unverified when flagged. | Vendor help documentation; exact regional split of selfie vs ID availability varies by country/account. |
| **UK Ofcom — Guidance on highly effective age assurance (Part 3 & Part 5)** (`https://www.ofcom.org.uk/online-safety/information-for-industry/guidance-for-services/guidance-on-highly-effective-age-assurance`, `...-and-other-part-5-duties`) | 2026-11-26 | **Independent regulator:** Distinguishes methods capable of high effectiveness (credit cards for 18+, Open Banking, reusable digital IDs, MNO checks, certified methods) from rejected methods (self-declaration, debit cards, T&Cs, behavioral inference); establishes four criteria (accuracy, robustness, reliability, fairness) and inclusion risk for unbanked users. | UK Online Safety Act jurisdiction; legal benchmark used here as independent regulatory evidence, not legal advice. |
| **UK ICO — Age assurance for the Children's Code (Opinion)** (`https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/childrens-code/age-assurance-for-the-children-s-code/`) | 2026-11-26 | **Independent data-protection regulator:** Requires risk-proportionate assurance, strict data minimization, purpose limitation (no ad/profiling reuse), and notes inadequacy of self-declaration for higher-risk processing. | UK GDPR context; cited as independent privacy/minimization benchmark. |
| **European Commission — EU Age Verification Blueprint / Digital Strategy** (`https://digital-strategy.ec.europa.eu/`) | 2026-11-26 | Official timeline (July 2025 v1, Oct 2025 v2 adding passports/ID cards + Digital Credentials API, April 2026 feature-ready + Member State recommendation targeting 2026-12-31); ZKP binary `over_18` presentation with anti-correlation; upstream onboarding via national eID, passport, ID card, or banking app. | Regional (EU Member States); real-world citizen adoption depends on national rollouts through end of 2026. |
| **CAMARA Project — KnowYourCustomerAgeVerification** (`https://github.com/camaraproject/KnowYourCustomerAgeVerification`) | 2026-11-26 | Open API specification (`minAge` / `ageThreshold`, `ageCheck`: `true`/`false`/`not_available`, optional `verifiedStatus`, OAuth consent); relies on telco-held subscriber KYC without sending DOB/documents to the app. | Technical specification only; actual carrier coverage, KYC verification depth per market, and commercial pricing depend on individual MNOs/aggregators. |
| **Stripe Identity Docs & Pricing** (`https://docs.stripe.com/identity`, `https://stripe.com/identity`) | 2026-11-26 | Published pricing (\$1.50/completed Document+Selfie; \$0.50/completed US SSN ID Number lookup; first 50 free; custom >2,000/month); confirms Document+Selfie uses biometric face-geometry matching and ID Number lookup collects Name, DOB, and US SSN. | Vendor pricing/docs; US-only limitation for ID Number lookup; enterprise discounts unpublished. |
| **Yoti Developer Docs** (`https://developers.yoti.com/`) | 2026-11-26 | Documents modular methods (credit card, mobile operator, email inference, Digital ID app, facial age estimation, document+selfie), binary threshold responses, and vendor deletion/privacy claims. | Vendor claims (security certs/immediate selfie deletion) are distinct from independent audit verification; enterprise B2B pricing is unpublished/quote-based. |
