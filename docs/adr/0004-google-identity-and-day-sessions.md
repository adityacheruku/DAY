# ADR 0004: Google identity and independent Day sessions

> Phase 2A reconciliation (2026-11-23): status remains **Proposed** except specifically superseded clauses. The Google-only/immediate-full-access assumption is superseded by approved Google + mobile OTP login with mandatory mobile verification for all accounts (D-004, S-002). The mechanism below is historical and incomplete, not an implementation-ready identity contract. Age assurance, public-age semantics, account linking/recovery, and replacement wire/data designs remain blocked (D-020–D-022). See the [decision register](../governance/decision-register.md). No token TTL, field, or new verification method is approved by this notice.

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Google account sign-in is planned. Day still needs its own account identifiers, API authorization, logout behavior, and credential lifecycle. Google email and profile imagery are unnecessary for matching movie companions.

## Decision

Plan Android Credential Manager sign-in with a backend-issued one-use nonce. The backend verifies the Google ID token, keys the identity by normalized verified issuer/subject, and issues a short-lived signed Day access token with a rotating opaque refresh credential. Access TTL is 15 minutes, refresh lifetime at most 7 days, and session absolute lifetime 30 days. Every API request checks current session/user status.

Keep access credentials in memory and protect refresh credentials with Android Keystore-backed storage without biometric requirements. Do not store Google tokens, email, or photos. Explicitly exclude facial recognition, face verification, biometric onboarding, and liveness checks from product, schema, and dependencies.

## Alternatives

Using a Google token directly for all Day requests couples API session policy to an external identity token. Email-based identity is unstable and unnecessarily personal. A managed identity broker could simplify lifecycle work but adds a provider dependency and must be evaluated separately if requirements change.

## Consequences

Day owns rotation, replay detection, key management, and session revocation. A lost refresh response may require sign-in again; automatic reuse is unsafe. Google OAuth configuration, Android package/signing certificates, and supported SDK versions must be confirmed before implementation. Google authentication does not verify real-world trust or age.
