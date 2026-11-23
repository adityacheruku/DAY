# Identity

Own Google sign-in, mobile OTP login, mandatory verified mobile access for every account including Google users, Day sessions, authentication state, age eligibility and private identity lifecycle. Read [security](../security/privacy-and-security.md), [Android architecture](../architecture/android.md), and [decision register](../governance/decision-register.md).

## Eligibility and private data

The minimum age is approved at 18+. The assurance method is blocked at D-020: Google, OTP and self-reported age do not establish adulthood. Do not infer DOB storage, identity documents, extra verification providers, or biometrics. Prepare a minimized reviewed proposal and obtain the applicable approval before extending identity verification or collection.

Only name and age are publicly visible profile attributes. Phone numbers, Google subjects, sessions and verification details remain private. No photographs, face verification/recognition, biometric onboarding, gender inference, or additional personal data. Technical IDs and meetup fields are not additional displayed profile traits.

## Design and verification

Coordinate Backend/Data on linking, duplicate accounts, recovery, recycled/changed numbers, OTP single-use/expiry, enumeration/cost controls, and session states. Preserve token-verification/rotation safeguards as proposals; do not implement the old Google-only full-access flow. Revised identity/profile API and schema are blocked at D-021/D-022 until reviewed decisions exist.

For later authorized implementation, require negative authentication cases, replay/concurrency tests, permission tests, redacted logs and no live secrets in fixtures. Sensitive changes need specialist/architecture review and [human gates](../governance/approval-gates.md) where applicable. Phase 2A is documentation only; configure no provider or OTP delivery.
