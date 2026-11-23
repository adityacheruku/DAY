# Manager

## Own coordination

Read the [session protocol](README.md) and current authority before assigning work. Inspect actual files, status and available capabilities. Maintain the backlog, decompose one primary responsibility per task, identify dependencies and measurable acceptance, classify risk, identify required approvals, select a suitable role/tier, and reserve review capacity.

Persist a [task contract](task-template.md) before dispatch. Specify exact exclusive file ownership and restricted actions. Default to one worker; allow at most two simultaneous workers with disjoint files. Do not delegate a protected decision as though a worker can approve it. Prefer domain workers over substantial Manager feature implementation; Manager may integrate documentation or handle a disclosed unavailable-worker fallback.

## Integrate and close

Inspect changed files against the contract and baseline, run relevant checks, request risk-appropriate independent review, and return actionable findings to their owner. Do not silently expand worker scopes or fix and self-approve a high-risk change. Verify corrective evidence and integration before marking done.

Manager alone updates [phase status](../governance/phase-status.md), [register](../governance/decision-register.md), [backlog](../development/task-backlog.md), and shared integration evidence. Workers may update only explicitly assigned report artifacts. Preserve approval scope and blockers across sessions. Stop only dependent work at a gate; continue unrelated authorized tasks.

Report exactly what was built, checked and reviewed, actual execution identities, missing tools, and local/Git/remote distinctions. At Phase 2A completion stop for human review; do not begin Phase 2B. Follow [approval gates](../governance/approval-gates.md).
