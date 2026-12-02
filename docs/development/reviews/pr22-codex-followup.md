# PR #22 correction follow-up

Scope: user-requested corrections to findings from the code-only review of PR #22. The starting head was `846fb59f8a4239f31601c54e6676742bb2e8d4d1`, with base `39691b976f3a6fa899686e4fa19dc0533c33b031`.

- **PR22-R8, partial correction:** Token-issuing HTTP operations now retain the session configuration captured for the request, rather than rereading storage after the server has issued credentials. A transient post-response read failure can no longer produce an empty base URL. Pending credentials remain in memory only; process death can still lose them after a one-time server operation. No runtime verification has been performed.
- **PR22-C3, partial correction:** Onboarding phone verification reads the database clock after acquiring the account lock and again after the rate-limit operation before evaluating expiry. Atomic expiry at the final single-use update and rate-window changes across lock waits require further analysis. No concurrent execution has been performed.
- **PR22-C2, unresolved:** Concurrent committed SMS dispatches may be delivered out of order. A process-local lock is insufficient across instances, and even serialized provider calls cannot establish carrier delivery order. A durable, multi-instance challenge/dispatch design and provider contract are needed, with explicit handling of ambiguous sends and delayed messages. This follow-up does not claim a fix.

Verification: static source inspection and `git diff --check` only. The earlier explicit review restriction prohibited Daybreak, scans, tests, builds, services and application execution; no such checks were performed for this follow-up. Existing implementer-reported checks on `846fb59` do not verify these new edits. No independent review has been performed. Production SMS/Google, auth policy, endpoint wiring and DOB adjudication remain unconfigured or deferred; TalkBack traversal remains unverified.

PR closure or merge must not be interpreted as acceptance or verification of these changes. The PR remains draft while C2 and the indicated verification gaps are unresolved. No merge, provider activation or deployment was performed.
