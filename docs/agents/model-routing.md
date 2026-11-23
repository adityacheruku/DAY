# Capability-based model routing

Discover available agent/model controls at session start. Capability tiers are task requirements, not permanent product model aliases or pricing promises. Select a supported suitable model; do not invent a name or unsupported configuration. Use exposed capability/cost information when available; if prices or actual runtime identity are unknown, say so.

| Tier | Typical assignments | Review expectation |
| --- | --- | --- |
| Lightweight | Formatting, file organization, small routine UI/test/config changes and bounded mechanical refactoring | Match risk, not apparent size; formatting does not need high-capability review by default |
| Moderate | Standard endpoints/ViewModels/repositories, integration checks, straightforward fixes and cross-document drafting | Independent review for Medium risk |
| High | Architecture, authentication, eligibility, privacy/access, concurrency, abuse prevention, difficult debugging and phase integration | Specialist/architecture review; human only at applicable gates |

Use small independent tasks, relevant context instead of whole-history copies where safe, minimal dependencies and focused checks. Default one worker, at most two disjoint workers. Avoid microservices, speculative abstractions or repeated broad checks to make agent activity appear productive. Optimize total correction/integration effort rather than the cheapest invocation alone.

Escalate when task complexity, security/domain risk, or two unsuccessful corrective attempts justify it. Record the reason and revised scope/tier. A high-risk one-line change still needs suitable review; a trivial formatting fix does not inherit high risk from its directory automatically.

Record task ID, role, requested tier, dispatch model if exposed, actual execution identity/model when exposed, fallback, outcome, verification and rework. Separate “override requested/accepted” from “actual runtime model independently confirmed.” Do not claim savings without measured cost evidence.

If agent execution/model override is unavailable, use current supported execution with a disclosed fallback; Manager may integrate documentation from read-only worker advice. Keep review distinct where possible and disclose weaker independence otherwise. A failure/mode restriction in one worker does not authorize overriding its instructions.

This is a reusable policy, not an automated router. Phase 2A exercised a Moderate requested dispatch (`gpt-6.2-sol`) for read-only handbook advice, inherited-model reconciliation, and separate review; actual runtime model switching and cost savings are not verified. See [execution evidence](../governance/phase-status.md).
